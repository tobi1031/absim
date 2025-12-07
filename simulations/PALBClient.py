import random
from typing import ByteString
import numpy as np
import constants
import env
import math
from Probe import Probe
# Assuming these modules exist in your simulation framework
from DeliverMessage import DeliverMessageWithDelay
from monitor import Monitor


class LinearModelRLS:
    """
    Online Recursive Least Squares (RLS) for Linear Regression.
    Models: y = w0 + w1*x1 + w2*x2
    Where:
        x1 = network_delay
        x2 = service_time
        y = total_response_latency
    """
    def __init__(self, num_features=2, delta=1.0, lambda_=0.7):
        """
        Initialize the RLS model.
        
        Args:
            num_features: Number of input features (excluding bias).
            delta: Initial uncertainty (larger value = faster initial learning).
            lambda_: Forgetting factor (0 < lambda_ <= 1). 
                     Values < 1 give more weight to recent data (adaptive).
        """
        self.num_features = num_features
        # Weights: [w0 (bias), w1, w2]
        self.w = np.zeros(num_features + 1)
        # Inverse correlation matrix P, numpy eye return a 2-D array with ones on the diagonal and zeros elsewhere.
        self.p = np.eye(num_features + 1) / delta
        self.lambda_ = lambda_

    def predict(self, x1, x2):
        """Make a prediction given network delay (x1) and service time (x2)."""
        x = np.array([1.0, x1, x2])  # [bias, net_delay, svc_time]
        return np.dot(self.w, x)

    def update(self, x1, x2, y):
        """Update the model with a new observation."""
        x = np.array([1.0, x1, x2])
        # Prediction error
        e = y - np.dot(self.w, x)
        # Gain vector, @ represents matrix multiplication
        Px = self.p @ x
        gain = Px / (self.lambda_ + x @ Px)
        # Update weights
        self.w += gain * e
        # Update inverse correlation matrix
        self.p = (self.p - np.outer(gain, Px)) / self.lambda_


class PALBClient:
    """
    Predictive Adaptive Load Balancer (PALB) Client.
    
    This client uses an online linear regression model per server to predict
    response latency based on network delay and service time.
    It uses asynchronous probing to continuously update its models and make decisions.
    """

    def __init__(self, id_, servers, demandWeight,
                 base_probe_interval=5, min_probe_interval=6, max_probe_interval=100,
                 concurrency=4, accessPattern="uniform", replicationFactor=3,
                 replica_select_strategy="expDelay"):
        """
        Initializes the PALB client.
        
        Args:
            env: SimPy environment.
            servers: List of server objects.
            base_probe_interval: Base interval for probing.
            min/max_probe_interval: Bounds for dynamic probe interval adjustment.
        """
        print(f"Creating PALBClient {id_} base_probe_interval={base_probe_interval} min_probe_interval={min_probe_interval} max_probe_interval={max_probe_interval}")
        self.id = "PALB" + id_
        self.servers = servers
        self.demandWeight = demandWeight
        self.concurrency = concurrency
        self.accessPattern = accessPattern
        self.replicationFactor = replicationFactor
        self.replica_select_strategy = replica_select_strategy
        self._rr_counter = 0

        self.base_probe_interval = base_probe_interval
        self.min_probe_interval = min_probe_interval
        self.max_probe_interval = max_probe_interval
        self.m = 6
        self.p = 4
        self.gamma = 10
        self.scale_factor = 2
        
        # Core state tracking
        self.pendingRequestsMap = {s: 0 for s in servers}
        self.taskSentTimeTracker = {}
        self.taskCounter = 0

        # --- PALB Specific State ---
        # One predictive model per server
        self.index = 2
        self.prediction_models = {s: LinearModelRLS() for s in servers}
        # Store the latest probe feedback for quick decision-making
        self.latest_probe_feedback = {s: None for s in servers}
        self.intervalTracker = {s: base_probe_interval for s in servers}

        # --- Monitors ---
        self.pendingRequestsMonitor = Monitor(name="PendingRequests")
        self.latencyTrackerMonitor = Monitor(name="ResponseHandler")
        self.edScoreMonitor = Monitor(name="edScoreMonitor") # Logs predicted latency

        self.rateMonitor = Monitor(name="AlphaMonitor")
        self.receiveRateMonitor = Monitor(name="ReceiveRateMonitor")
        self.tokenMonitor = Monitor(name="TokenMonitor")
        self.modelMonitor = Monitor(name="ModelMonitor")
        self.probeIntervalMonitor = Monitor(name="ProbeRateMonitor")
        self.chooseErrorRateMonitor = Monitor(name="chooseErrorRateMonitor")
        self.chooseErrorCount = 0
        self.totalCount = 0

        # Start the asynchronous probing loop
        self.signalCount = 0
        self.keepProbing = True
        for server in self.servers:
            env.env.process(self._async_probing_loop(server))

    def signalDone(self, signalCount):
        self.signalCount += 1
        if(self.signalCount) == signalCount:
            self.keepProbing = False

    def _dynamic_probe_interval(self, server):
        """
        A simple dynamic probe interval formula.
        Probes faster if the model is uncertain or the server is critical.
        For now, we use a fixed interval, but this can be enhanced.
        """
        # scale utilization to [0, 5]
        # inner_value = 
        calculated_internal = self.m + self.gamma * math.pow( 
            self.latest_probe_feedback[server]['utilization'] * self.scale_factor - math.pow(self.p / self.gamma, 1.0 / 3),
            3)

        new_interval =  min(calculated_internal, self.max_probe_interval)
        new_interval = max(self.min_probe_interval, new_interval)
        
        new_interval = 12
        self.intervalTracker[server] = new_interval


        value = str(server.id) + ' ' + \
                str(self.latest_probe_feedback[server]['utilization']) + ' ' + \
                str(self.latest_probe_feedback[server]['utilization'] * self.scale_factor) + ' ' + \
                str(calculated_internal) + ' ' + str(new_interval)
        self.probeIntervalMonitor.observe( value = value)

        # print("client", self.id, "server", server.id, "new_interval", new_interval,
        #       "utilization", self.latest_probe_feedback[server]['utilization'],
        #       "scaled utilization", self.latest_probe_feedback[server]['utilization'] * self.scale_factor,
        #       "inner_value", inner_value,
        #       "calculated_internal", calculated_internal)

    def _send_probe(self, server):
        """Sends a single probe to a server and updates the model upon response."""
        probe = Probe(self, server)
        # Wait for the server's structured feedback
        feedback = yield env.env.process(probe.sendProbe())
        
        estimated_network_delay = feedback['nwDelay']       # network是独立的，包含了往返延迟
        # service_delay是模拟计算，不是实际的
        estimated_service_delay = feedback["serviceTime"] * (feedback["queueSizeAfter"] ** self.index)
        ground_truth_latency = estimated_network_delay + feedback['serviceTime'] + feedback['waitingTime']

        # --- Update the predictive model ---
        model = self.prediction_models[server]
        model.update(estimated_network_delay, estimated_service_delay, ground_truth_latency)
        
        # print("server", server.id, "feedback", feedback)
        # --- Cache the latest feedback for scheduling ---
        self.latest_probe_feedback[server] = {
            'network_delay': estimated_network_delay,
            'service_time': feedback['serviceTime'] + feedback['waitingTime'],
            'queue_size_before': feedback['queueSizeBefore'],
            'queue_size_after': feedback['queueSizeAfter'],
            'utilization': feedback['utilization'],
            'feedback_raw': feedback
        }

        # update probe interval based on latest feedback
        self._dynamic_probe_interval(server)

    def _async_probing_loop(self, server):
        """Background process that probes each server at a (potentially) dynamic rate."""
        while self.keepProbing:
            # print(f"Probing {server.id} at interval {self.intervalTracker[server]} signalCount {self.signalCount}")
            env.env.process(self._send_probe(server))
                # Wait before probing the next server (or the same one again in next cycle)
                # yield env.env.timeout(10)
            # Wait for a full cycle before starting the next
            yield env.env.timeout(self.intervalTracker[server])

    def schedule(self, task, replicaSet=None):
        """Main scheduling logic: choose the server with the lowest predicted latency."""
        best_server = None
        best_score = float('inf')

        if (self.accessPattern == "uniform"):
            firstReplicaIndex = random.randint(0, len(self.servers) - 1)
        elif(self.accessPattern == "zipfian"):
            firstReplicaIndex = np.random.zipf(1.5) % len(self.servers)

        if (replicaSet is None):
            replicaSet = [self.servers[i % len(self.servers)]
                          for i in range(firstReplicaIndex,
                                         firstReplicaIndex +
                                         self.replicationFactor)]

        for server in replicaSet:
            feedback = self.latest_probe_feedback[server]
            if feedback is None:
                # Fallback: if no probe data, use pending requests as a proxy
                score = self.pendingRequestsMap[server]
            else:
                # Calculate score based on the selected strategy
                if self.replica_select_strategy == "expDelay":
                    # Use the trained model to predict latency, score is predicted latency actually
                    model = self.prediction_models[server]
                    score = model.predict(feedback['network_delay'], 
                        (feedback["queue_size_after"] ** self.index) * feedback['service_time'])
                elif self.replica_select_strategy == "LOR":
                    # Score equals queue length
                    score = feedback["queue_size_after"]
                elif self.replica_select_strategy == "round_robin":
                    # For round-robin, we need to implement a different selection mechanism
                    # We'll use a simple counter-based approach
                    score = self.servers[self._rr_counter % len(self.servers)]
                    self._rr_counter += 1
                elif self.replica_select_strategy == "queueLenXserviceTime":
                    # Score equals queueLen * serviceTime
                    score = feedback["queue_size_after"] * feedback['service_time']
                elif self.replica_select_strategy == "random":
                    # Random score
                    score = random.random()
                else:
                    # Default to expDelay if unknown strategy
                    model = self.prediction_models[server]
                    score = model.predict(feedback['network_delay'], 
                        (feedback["queue_size_after"] ** self.index) * feedback['service_time'])

            if score < best_score:
                best_score = score
                best_server = server

        # Log the prediction for monitoring
        if best_server and self.latest_probe_feedback[best_server] is not None:
            fb = self.latest_probe_feedback[best_server]['feedback_raw']
            self.edScoreMonitor.observe(f"{best_server.id} {fb['queueSizeAfter']} {fb['serviceTime']} {best_score} {self.pendingRequestsMap[best_server]}")

        # fall back to random
        if best_server is None:
            best_server = random.choice(replicaSet)

        value = [str(server.serviceTime)+' ' for server in replicaSet]
        if best_server.serviceTime != min(x.serviceTime for x in replicaSet):
            self.chooseErrorCount += 1
        self.totalCount += 1
        self.chooseErrorRateMonitor.observe(value = ' '.join(value) + ' ' + str(best_server.serviceTime) + ' ' + str(self.chooseErrorCount/self.totalCount))            
        # print("service rate list", value, "choose ", best_server.serviceTime, "predict latency", best_predicted_latency, "error rate", self.chooseErrorCount/self.totalCount)


        self._send_task(task, best_server)

        # wait for response
        env.env.process(self.onResponseReceived(best_server, task))

        self.onResponseReceived(best_server, task)

    def _send_task(self, task, server):
        """Sends the actual task and updates bookkeeping."""
        self.pendingRequestsMap[server] += 1
        self.taskSentTimeTracker[task] = env.env.now
        self.pendingRequestsMonitor.observe(f"{server.id} {self.pendingRequestsMap[server]}")
        
        latency = constants.get_nw_latency()
        messageDeliver = DeliverMessageWithDelay()
        env.env.process(messageDeliver.run(task, latency, server))

    def onResponseReceived(self, server, task):
        yield task.completionEvent
        feedback = task.completionEvent.value
        network_delay = constants.get_nw_latency()
        yield env.env.timeout(network_delay)
        """Callback when a response is received."""
        self.pendingRequestsMap[server] -= 1
        self.pendingRequestsMonitor.observe(f"{server.id} {self.pendingRequestsMap[server]}")

        response_latency = env.env.now - self.taskSentTimeTracker[task]
        total_network_delay = response_latency - feedback['serviceTime'] - feedback['waitingTime']

        model = self.prediction_models[server]
        score = model.predict(total_network_delay, feedback['serviceTime'])
        # print("score", score, "real latency", response_latency, 
        #         "model params", model.w, 
        #         "total network delay", total_network_delay,
        #         "service time", feedback['serviceTime'],
        #         "waiting time", feedback['waitingTime'],
        #         "queueSizeAfter * serviceTime", (feedback['queueSizeAfter'] if feedback['queueSizeAfter'] > 0 else 1) * feedback['serviceTime'])
        self.modelMonitor.observe(f"{score} {response_latency}")


        self.latencyTrackerMonitor.observe(f"{server.id} {response_latency}")
        del self.taskSentTimeTracker[task]