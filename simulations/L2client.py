import random
import env
import constants
from monitor import Monitor
from Probe import Probe
from DeliverMessage import DeliverMessageWithDelay

class L2Client:
    """
    L2 Replica Selection Algorithm Client.
    
    This client implements the L2 algorithm as described in the paper:
    "Performance Analysis and Improvement of Replica Selection Algorithms for Key-Value Stores".
    
    It offers two probing modes:
    - SYNC: Sends probes to all replicas on every scheduling decision.
    - ASYNC: Maintains a background process that periodically refreshes server state.
    """

    PROBING_MODE_SYNC = "sync"
    PROBING_MODE_ASYNC = "async"

    def __init__(self, id_, servers, demandWeight, probing_mode=PROBING_MODE_ASYNC, async_probe_interval=100):
        print("L2Client initialized with demand weight", demandWeight)
        self.id = id_
        self.servers = servers
        self.demandWeight = demandWeight
        self.probing_mode = probing_mode
        self.async_probe_interval = async_probe_interval
        
        # --- Core State ---
        self.pendingRequestsMap = {s: 0 for s in servers} # Tracks outstanding requests per server
        self.serviceTimeMap = {s: 0 for s in servers} # Tracks service time per server
        self.taskSentTimeTracker = {} # Tracks send time for latency calculation
        self.id = random.randint(1000, 9999)
        self.taskCounter = 0

        # --- Probing State ---
        # For SYNC mode, this is populated on-demand.
        # For ASYNC mode, this is continuously updated by a background process.
        self.probeState = {s: None for s in servers} # Will hold the latest probe response dict

        # --- Monitors (as requested) ---
        self.pendingRequestsMonitor = Monitor(name="PendingRequests")
        self.latencyTrackerMonitor = Monitor(name="ResponseHandler")
        self.edScoreMonitor = Monitor(name="edScoreMonitor")
        self.rateMonitor = Monitor(name="AlphaMonitor")
        self.receiveRateMonitor = Monitor(name="ReceiveRateMonitor")
        self.tokenMonitor = Monitor(name="TokenMonitor")
        self.edScoreMonitor = Monitor(name="edScoreMonitor")        

        # --- Start Async Probing if needed ---
        if self.probing_mode == self.PROBING_MODE_ASYNC:
            env.env.process(self._asyncProbingLoop())

    def _asyncProbingLoop(self):
        """Background process for asynchronous probing."""
        while True:
            yield env.env.timeout(self.async_probe_interval)
            for server in self.servers:
                env.env.process(self._sendProbe(server))

    def _sendProbe(self, server):
        """Sends a single probe to a server and updates the local state upon response."""
        probe = Probe(self, server)
        feedback = yield env.env.process(probe.sendProbe())
        self.probeState[server] = feedback

    def _probeAllSync(self):
        """Synchronously probes all replicas in the set and returns their states."""
        # Send all probes concurrently
        for server in self.servers:
            yield env.env.process(self._sendProbe(server))
        probe_states = {s: self.probeState[s] for s in self.servers if self.probeState[s] is not None}
        return probe_states

    def schedule(self, task):
        """Main entry point for scheduling a task using the L2 algorithm."""

        if self.probing_mode == self.PROBING_MODE_SYNC:
            # Synchronous probing: get fresh data for all replicas now
            # probe_states is a dict of server -> metric
            probe_states = yield env.env.process(self._probeAllSync())
            # Update the global state for consistency (though not strictly needed for sync)

        else:
            # Asynchronous probing: use the latest cached state
            # Filter out servers with no valid probe data yet (fallback to pending count)
            # TODO: probe_states is a snapshot, but do we need sync operation here?
            probe_states = {s: self.probeState[s] for s in self.servers if self.probeState[s] is not None}
            if not probe_states: # Fallback if no probes have returned yet
                chosen_replica = min(self.servers, key=lambda s: self.pendingRequestsMap[s])
                self._sendTask(task, chosen_replica)
                return

        # --- L2 Algorithm Logic ---
        # Phase 1: Find the subset with the least number of outstanding requests (LOSK)
        min_pending = min(self.pendingRequestsMap[s] for s in probe_states.keys())
        losk_subset = [s for s in probe_states.keys() if self.pendingRequestsMap[s] == min_pending]

        # Phase 2: Among the LOSK subset, choose the one with the smallest estimated delay (LRPT-like)
        # We use 'responseTime' which is waitingTime + serviceTime, or compute it if needed.
        def _calculate_score(server):
            state = probe_states[server]
            # The paper uses RPT (Response Time). We can use the total observed time.
            # Alternatively, we could use response time record by client
            response_time = state.get('waitingTime', 0) + state.get('serviceTime', 0)
            
            # For monitoring purposes, we also calculate the C3-like score components
            theta = 1 + self.pendingRequestsMap[server] + state.get('queueSizeAfter', 0)
            total_score = (theta ** 3) * state.get('serviceTime', 1.0) # Mimicking C3's cubic penalty
            
            # Log the score components as requested
            self.edScoreMonitor.observe(f"{server.id} {state.get('queueSizeAfter', 0)} {state.get('serviceTime', 0)} {theta} {total_score}")
            
            return response_time

        chosen_replica = min(losk_subset, key=_calculate_score)
        self._sendTask(task, chosen_replica)
    
        # wait for response 
        yield env.env.process(self.task.completionEvent)
        print("[Client]", self.id, "task", task.id, "completed at time", env.env.now)
        delay = constants.NW_LATENCY_BASE + \
            random.normalvariate(constants.NW_LATENCY_MU,
                                 constants.NW_LATENCY_SIGMA)
        yield env.env.timeout(delay)
        self.onResponseReceived(server, task)

    def _sendTask(self, task, server):
        """Sends the actual task and updates bookkeeping."""
        self.pendingRequestsMap[server] += 1
        self.taskSentTimeTracker[task] = env.env.now
        # Record pending request count after sending
        self.pendingRequestsMonitor.observe(f"{server.id} {self.pendingRequestsMap[server]}")
        
        delay = constants.NW_LATENCY_BASE + \
            random.normalvariate(constants.NW_LATENCY_MU,
                                 constants.NW_LATENCY_SIGMA)
        # Pass the client itself so ResponseHandler can call back
        messageDeliveryProcess = DeliverMessageWithDelay()
        env.env.process(messageDeliveryProcess.run(self, task, delay, server))

    def onResponseReceived(self, server, task):
        """
        Callback for when a response is received.
        This should be called by the modified DeliverMessageWithDelay/Server.
        """
        # Update pending requests
        self.pendingRequestsMap[server] -= 1
        # Record pending request count after receiving response
        self.pendingRequestsMonitor.observe(f"{server.id} {self.pendingRequestsMap[server]}")

        # Calculate and record latency
        latency = env.env.now - self.taskSentTimeTracker[task]
        self.serviceTimeMap[server] = latency
        self.latencyTrackerMonitor.observe(f"{server.id} {latency}")

        # Clean up
        del self.taskSentTimeTracker[task]