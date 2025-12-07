import simpy
import random
import env
import constants
from collections import deque
from DeliverMessage import DeliverMessageWithDelay
from Probe import Probe
from monitor import Monitor
from distribution_tracker import NormalDistributionTracker

class PrequalClient:
    """
    Prequal Load Balancer Client Implementation.
    
    Implements the core ideas from "Load is not what you should balance: Introducing Prequal":
    - Hot-Cold Lexicographic (HCL) rule for replica selection.
    - Asynchronous and Synchronous probing modes.
    - Focus on RIF (Requests-In-Flight) and Estimated Latency.
    """

    MODE_SYNC = "sync"
    MODE_ASYNC = "async"

    def __init__(self, id_, servers, demandWeight, mode=MODE_ASYNC,
                 pool_size=16, probe_timeout=100, probe_interval = 0.5, 
                 r_probe=6, r_remove=1, QRIF=0.6):
        """
        Initializes the Prequal client.
        
        Args:
            env: SimPy environment.
            servers: List of server objects.
            networkLatencyGenerator: Function to generate network delay.
            mode: 'sync' or 'async'.
            pool_size: Max size of the async probe pool.
            probe_timeout: Time (in sim time units) after which a probe is considered stale.
            r_probe: Number of probes to send per query (for async mode, influences pool refill).
            r_remove: Number of probes to remove from the pool per query (for staleness/degradation control).
            QRIF: Quantile threshold for distinguishing 'hot' vs 'cold' replicas.
        """
        print(f"Creating PrequalClient {id_} mode={mode} probe_timeout={probe_timeout} probe_interval={probe_interval} r_probe={r_probe} ")
        self.id = "Prequal" + str(id_)
        self.servers = servers
        self.mode = mode
        self.demandWeight = demandWeight
        
        # Prequal-specific parameters
        self.pool_size = pool_size
        self.probe_timeout = probe_timeout # probe生命周期
        self.probe_interval = probe_interval
        self.r_probe = r_probe
        self.r_remove = r_remove
        self.QRIF = QRIF
        
        # Core state tracking
        self.pendingRequestsMap = {s: 0 for s in servers}
        self.taskSentTimeTracker = {}
        self.taskCounter = 0

        # --- Async Mode State ---
        # Probe Pool: A list of tuples (server, feedback_dict, timestamp, reuse_count)
        self.probe_pool = deque(maxlen=self.pool_size)
        self.total_probes_received = 0 # For estimating RIF distribution

        # --- Monitors ---
        self.pendingRequestsMonitor = Monitor(name="PendingRequests")
        self.latencyTrackerMonitor = Monitor(name="ResponseHandler")
        self.rateMonitor = Monitor(name="AlphaMonitor")
        self.receiveRateMonitor = Monitor(name="ReceiveRateMonitor")
        self.tokenMonitor = Monitor(name="TokenMonitor")
        self.edScoreMonitor = Monitor(name="edScoreMonitor")# Will log HCL components
        self.probeIntervalMonitor = Monitor(name="probeIntervalMonitor")
        self.lastProbeTime = 0
        self.chooseErrorRateMonitor = Monitor(name="chooseErrorRateMonitor")
        self.chooseErrorCount = 0
        self.totalCount = 1
        
        # --- Distribution Tracker ---
        self.queue_size_distribution = NormalDistributionTracker()

        # Start async probing loop if in async mode
        self.signalCount = 0
        self.keepProbing = True

    def signalDone(self, signalCount):
        self.signalCount += 1
        if(self.signalCount) == signalCount:
            self.keepProbing = False

    def get_queue_size_percentile(self, percentile):
        """
        Get the queue size value at the specified percentile.
        
        Args:
            percentile (float): Percentile value between 0 and 100
            
        Returns:
            float: The queue size value at the specified percentile
        """
        return self.queue_size_distribution.get_percentile(percentile)
        
    def get_queue_size_statistics(self):
        """
        Get current queue size distribution statistics.
        
        Returns:
            dict: Dictionary containing mean, std_dev, and data count
        """
        return self.queue_size_distribution.get_statistics()

    def _async_probing_loop(self):
        """Background process that continuously refills the probe pool."""
        # Simplified to perform just one iteration of probing
        # Determine how many probes to send based on r_probe and current pool state
        self.probeIntervalMonitor.observe(env.env.now - self.lastProbeTime)
        self.lastProbeTime = env.env.now
        server_to_probe = random.sample(self.servers, k=min(self.r_probe, len(self.servers)))
        for s in server_to_probe:
            # print(f"PrequalClient {self.id} Sending async probe to server {s.id}")
            env.env.process(self._send_async_probe(s))
        # Removed the yield and loop to make it a one-time operation

    def _send_async_probe(self, server):
        """Sends an async probe and adds the result to the pool upon receipt."""
        probe = Probe(self, server)
        feedback = yield env.env.process(probe.sendProbe())
        # print("timestamp", env.env.now, "server", server.id, "get feedback", feedback)
        
        # Add queueSizeAfter value to the distribution tracker
        if feedback and 'queueSizeAfter' in feedback:
            self.queue_size_distribution.add_data_point(feedback['queueSizeAfter'])
        
        # Check if there's already a probe for this server in the pool
        for existing_probe in self.probe_pool:
            if existing_probe['server'] == server:
                # Update the existing probe with new feedback and timestamp
                existing_probe['feedback'] = feedback
                existing_probe['timestamp'] = env.env.now
                existing_probe['reuse_count'] = 0
                return
        
        # If no existing probe for this server, add a new one
        self.probe_pool.append({
            'server': server,
            'feedback': feedback,
            'timestamp': env.env.now,
            'reuse_count': 0
        })
        self.total_probes_received += 1

        # Enforce pool size limit (FIFO eviction if full)
        if len(self.probe_pool) > self.pool_size:
            self.probe_pool.popleft()

    def _send_sync_probe(self, server):
        """Helper to send a single sync probe."""
        probe = Probe(self, server)
        feedback = yield env.env.process(probe.sendProbe()) # Returns a generator
        
        # Add queueSizeAfter value to the distribution tracker
        if feedback and 'queueSizeAfter' in feedback:
            self.queue_size_distribution.add_data_point(feedback['queueSizeAfter'])
            
        return feedback

    def _get_fresh_probes_sync(self):
        """Synchronously probes probe all replicas from the set."""
        
        # Collect all results
        fresh_probes = []
        for s in self.servers:
            feedback = env.env.process(self._send_sync_probe(s))
            fresh_probes.append({'server': s, 'feedback': feedback})
        return fresh_probes

    def _remove_stale_or_worst_probes(self):
        """Implements probe removal to combat staleness and degradation."""
        probes_to_remove = int(self.r_remove)
        for _ in range(probes_to_remove):
            if not self.probe_pool:
                break
            # Alternate between removing oldest and worst (simplified: always remove oldest for now)
            # A full implementation would track 'worst' based on HCL ranking.
            self.probe_pool.popleft() # Remove oldest

    def _classify_hot_cold(self, probe_list):
        """Classifies probes as 'hot' or 'cold' based on RIF and QRIF."""
        if not probe_list:
            return [], []

        # Extract RIF values (queueSizeAfter is the server-side RIF)
        rif_values = [p['feedback']['queueSizeAfter'] for p in probe_list]
        rif_values.sort()
        # Estimate the QRIF quantile
        # idx = min(int(self.QRIF * len(rif_values)), len(rif_values) - 1)
        # rif_threshold = rif_values[idx] if rif_values else 0
        rif_threshold = self.get_queue_size_percentile(self.QRIF)
        # print(f"PrequalClient {self.id} rif_threshold={rif_threshold}")

        hot_probes = []
        cold_probes = []
        for p in probe_list:
            if p['feedback']['queueSizeAfter'] > rif_threshold:
                hot_probes.append(p)
            else:
                cold_probes.append(p)
        return hot_probes, cold_probes

    def schedule(self, task):
        """Main scheduling logic using the Prequal HCL rule."""
        # Execute _async_probing_loop once for each task scheduled
        if self.mode == self.MODE_ASYNC:
            self._async_probing_loop()
            
        # Select candidate probes based on mode
        candidate_probes = []
        if self.mode == self.MODE_SYNC:
            candidate_probes = self._get_fresh_probes_sync()
        else: # ASYNC mode
            # Use the current probe pool as candidates
            # Filter out stale probes
            current_time = env.env.now
            valid_probes = [
                p for p in self.probe_pool 
                if (current_time - p['timestamp']) <= self.probe_timeout
            ]
            candidate_probes = valid_probes[:]

        # Fallback if no probes are available
        # 感觉应该实现fallback是weighted round robin
        if not candidate_probes:
            # print(f"PrequalClient {self.id} no probes available, sending to random server")
            chosen_server = random.choice(self.servers)
            self.send_task(task, chosen_server)
            return

        # --- Prequal HCL Rule ---
        hot_probes, cold_probes = self._classify_hot_cold(candidate_probes)
        # print("rif threshold", self.get_queue_size_percentile(self.QRIF))
        # for hot_p in hot_probes:
        #     print("hot server id", hot_p['server'].id, "waitingTime", hot_p['feedback']['waitingTime'],
        #     "serviceTime", hot_p['feedback']['serviceTime'], "indeed service time", hot_p["server"].serviceTime,
        #     "queueSizeBefore", hot_p['feedback']['queueSizeBefore'],
        #     "queueSizeAfter", hot_p['feedback']['queueSizeAfter'])
        # for cold_p in cold_probes:
        #     print("cold server id", cold_p['server'].id, "waitingTime", cold_p['feedback']['waitingTime'],
        #     "serviceTime", cold_p['feedback']['serviceTime'], "indeed service time", cold_p["server"].serviceTime,
        #     "queueSizeBefore", cold_p['feedback']['queueSizeBefore'],
        #     "queueSizeAfter", cold_p['feedback']['queueSizeAfter'])

        if hot_probes and not cold_probes:
            # print(self.get_queue_size_statistics())
            # All are hot: choose the one with lowest RIF (queueSizeAfter)
            chosen_probe = min(hot_probes, key=lambda p: p['feedback']['queueSizeAfter'])
        elif cold_probes:
            # print("using cold probes")
            # There are cold ones: choose the one with lowest estimated latency
            # Estimated latency = waitingTime + serviceTime
            chosen_probe = min(cold_probes, key=lambda p: p['feedback']['waitingTime'] + p['feedback']['serviceTime'])
        else:
            chosen_probe = random.choice(candidate_probes)

        chosen_server = chosen_probe['server']
        # print(f"{self.id} sending to {chosen_server.id}")
        # Log the decision metrics for edScoreMonitor
        fb = chosen_probe['feedback']
        est_latency = fb['waitingTime'] + fb['serviceTime']
        self.edScoreMonitor.observe(f"{chosen_server.id} {fb['queueSizeAfter']} {fb['serviceTime']} {est_latency} {self.QRIF}")

        self.send_task(task, chosen_server)

        # Wait for the task to complete
        env.env.process(self.onResponseReceived(chosen_server, task))

        # In async mode, perform probe maintenance
        if self.mode == self.MODE_ASYNC:
            self._remove_stale_or_worst_probes()

    def send_task(self, task, server):
        """Sends the actual task and updates bookkeeping."""
        self.pendingRequestsMap[server] += 1
        self.taskSentTimeTracker[task] = env.env.now
        self.pendingRequestsMonitor.observe(f"{server.id} {self.pendingRequestsMap[server]}")
        
        latency = constants.get_nw_latency()
        messageWithDelay = DeliverMessageWithDelay()
        env.env.process(messageWithDelay.run(task, latency, server))

    def onResponseReceived(self, server, task):
        """Callback when a response is received."""
        yield task.completionEvent
        delay: float = constants.get_nw_latency()  
        yield env.env.timeout(delay)

        self.pendingRequestsMap[server] -= 1
        self.pendingRequestsMonitor.observe(f"{server.id} {self.pendingRequestsMap[server]}")

        latency = env.env.now - self.taskSentTimeTracker[task]
        self.latencyTrackerMonitor.observe(f"{server.id} {latency}")
        
        # Write latency data to the task's latencyMonitor if it exists
        if task.latencyMonitor is not None:
            task.latencyMonitor.observe(f"{server.id} {latency} {self.id}")
            
        del self.taskSentTimeTracker[task]