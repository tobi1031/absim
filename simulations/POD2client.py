from simpy import Process
import env
import random
import task
from Probe import Probe
from DeliverMessage import DeliverMessageWithDelay
from monitor import Monitor

class ProbingP2CClient:
    """
    Probing-based Power of Two Choices (P2C) Client.
    
    This client implements P2C by actively probing two randomly selected
    replicas to obtain their real-time queue state before making a decision.
    
    Requirements:
    1. No backpressure implementation.
    2. Uses probe requests to fetch server state.
    3. Makes decision based on the probe response dictionary.
    """

    def __init__(self, id_, servers, demandWeight):
        self.id = id_
        self.servers = servers
        self.demandWeight = demandWeight

        self.taskCounter = 0
        self.pendingRequestsMap = {s: 0 for s in servers} # Tracks outstanding requests per server
        self.serviceTimeMap = {s: 0 for s in servers} # Tracks service time per server
        self.taskSentTimeTracker = {} # Tracks send time for latency calculation

        # We don't need pendingRequestsMap for decision-making,
        # but we keep it for compatibility with ResponseHandler if used.
        self.pendingRequestsMap = {s: 0 for s in servers}
        self.pendingRequestsMonitor = Monitor(name="PendingRequests")
        self.latencyTrackerMonitor = Monitor(name="ResponseHandler")
        self.rateMonitor = Monitor(name="AlphaMonitor")
        self.receiveRateMonitor = Monitor(name="ReceiveRateMonitor")
        self.tokenMonitor = Monitor(name="TokenMonitor")
        self.edScoreMonitor = Monitor(name="edScoreMonitor")

    def schedule(self, task):
        """
        Schedules a task using the probing-based P2C algorithm.
        """
        if len(replicaSet) == 0:
            raise ValueError("Replica set is empty")

        # --- Step 1: Select two random distinct replicas ---
        if len(replicaSet) == 1:
            chosen_replica = replicaSet[0]
        else:
            # Randomly sample two distinct replicas
            probed_replicas = random.sample(replicaSet, 2)
            
            # --- Step 2: Send probe requests to both replicas ---
            probe_responses = {}
            for replica in probed_replicas:
                probe = Probe(self, replica)
                metric = yield env.env.process(probe.sendProbe())
                probe_responses[replica] = metric

            # --- Step 3: Make decision based on probe responses ---
            # We use 'queueSizeAfter' as the primary load indicator,
            # which represents the queue length after the probe is enqueued.
            # This is the most accurate metric for predicting future delay.
            replica_a, replica_b = probed_replicas
            load_a = probe_responses[replica_a]["queueSizeAfter"]
            load_b = probe_responses[replica_b]["queueSizeAfter"]
            
            # Choose the replica with the smaller queue
            chosen_replica = replica_a if load_a <= load_b else replica_b

        # --- Step 4: Send the actual task to the chosen replica ---
        self._sendTask(task, chosen_replica)

        # --- Step 5: Wait for the response ---
        yield env.env.process(self.task.completionEvent)
        delay = constants.NW_LATENCY_BASE + \
            random.normalvariate(constants.NW_LATENCY_MU,
                                 constants.NW_LATENCY_SIGMA)
        yield env.env.timeout(delay)
        print("[Client]", self.id, "task", task.id, "completed at time", env.env.now)
        self._onResponseReceived(chosen_replica, task)

    def _sendTask(self, task, server):
        """Sends the actual (non-probe) task to the server."""
        # For non-probe tasks, we don't expect a structured feedback dict,
        # so we can pass None or a dummy object as the response channel.
        self.pendingRequestsMap[server] += 1
        self.taskSentTimeTracker[task] = env.env.now
        # Record pending request count after sending
        self.pendingRequestsMonitor.observe(f"{server.id} {self.pendingRequestsMap[server]}")

        latency = constants.NW_LATENCY_BASE + \
            random.normalvariate(constants.NW_LATENCY_MU,
                                 constants.NW_LATENCY_SIGMA)
        messageDeliveryProcess = DeliverMessageWithDelay()
        env.env.process(messageDeliveryProcess.run(self, task, latency, server))
        self.pendingRequestsMap[server] += 1
    
    def _onResponseReceived(self, server, task):
        self.pendingRequestsMap[server] -= 1
        # Record pending request count after receiving response
        self.pendingRequestsMonitor.observe(f"{server.id} {self.pendingRequestsMap[server]}")

        # Calculate and record latency
        latency = env.env.now - self.taskSentTimeTracker[task]
        self.serviceTimeMap[server] = latency
        self.latencyTrackerMonitor.observe(f"{server.id} {latency}")

