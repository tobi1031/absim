import simpy
import random
import numpy as np
import constants
import env
import task
from collections import deque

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
    def __init__(self, num_features=2, delta=1.0, lambda_=0.99):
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
        # Inverse correlation matrix P
        self.P = np.eye(num_features + 1) / delta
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
        # Gain vector
        Px = self.P @ x
        gain = Px / (self.lambda_ + x @ Px)
        # Update weights
        self.w += gain * e
        # Update inverse correlation matrix
        self.P = (self.P - np.outer(gain, Px)) / self.lambda_


class PALBClient:
    """
    Predictive Adaptive Load Balancer (PALB) Client.
    
    This client uses an online linear regression model per server to predict
    response latency based on network delay and service time.
    It uses asynchronous probing to continuously update its models and make decisions.
    """

    def __init__(self, id_, servers, demandWeight,
                 base_probe_interval=500, min_probe_interval=100, max_probe_interval=2000):
        """
        Initializes the PALB client.
        
        Args:
            env: SimPy environment.
            servers: List of server objects.
            base_probe_interval: Base interval for probing.
            min/max_probe_interval: Bounds for dynamic probe interval adjustment.
        """
        print(f"Creating PALBClient {id_} base_probe_interval={base_probe_interval} min_probe_interval={min_probe_interval} max_probe_interval={max_probe_interval}")
        self.id = id_
        self.servers = servers
        self.demandWeight = demandWeight

        self.base_probe_interval = base_probe_interval
        self.min_probe_interval = min_probe_interval
        self.max_probe_interval = max_probe_interval
        
        # Core state tracking
        self.pendingRequestsMap = {s: 0 for s in servers}
        self.taskSentTimeTracker = {}
        self.id = random.randint(1000, 9999)
        self.taskCounter = 0

        # --- PALB Specific State ---
        # One predictive model per server
        self.prediction_models = {s: LinearModelRLS() for s in servers}
        # Store the latest probe feedback for quick decision-making
        self.latest_probe_feedback = {s: None for s in servers}

        # --- Monitors ---
        self.pendingRequestsMonitor = Monitor(name="PendingRequests")
        self.latencyTrackerMonitor = Monitor(name="ResponseHandler")
        self.edScoreMonitor = Monitor(name="edScoreMonitor") # Logs predicted latency

        self.rateMonitor = Monitor(name="AlphaMonitor")
        self.receiveRateMonitor = Monitor(name="ReceiveRateMonitor")
        self.tokenMonitor = Monitor(name="TokenMonitor")

        # Start the asynchronous probing loop
        env.env.process(self._async_probing_loop())

    def _dynamic_probe_interval(self, server):
        """
        A simple dynamic probe interval formula.
        Probes faster if the model is uncertain or the server is critical.
        For now, we use a fixed interval, but this can be enhanced.
        """
        # Placeholder for a more sophisticated formula.
        # Example idea: Increase frequency if prediction error is high.
        return self.base_probe_interval

    def _get_network_latency(self):
        delay = constants.get_nw_latency()
        return delay

    def _send_probe(self, server):
        """Sends a single probe to a server and updates the model upon response."""
        self.taskCounter += 1
        probe_task = task.Task(
            id_=f"Probe.{self.id}.{self.taskCounter}",
            latencyMonitor=None,
            isProbe=True
        )
        response_store = simpy.Store(env.env)
        send_latency = self._get_network_latency()
        
        messageDeliveryProcess = DeliverMessageWithDelay()
        env.env.process(
            messageDeliveryProcess.run(probe_task, send_latency, server)
        )
        
        # Wait for the server's structured feedback
        feedback = yield response_store.get()
        recv_time = env.env.now
        
        # Calculate ground truth: total round-trip latency from client's perspective
        # The probe was sent at (recv_time - send_latency - processing_time - recv_latency)
        # But we don't know recv_latency. We approximate total latency as:
        # observed_total_latency ≈ send_latency + feedback['waitingTime'] + feedback['serviceTime'] + recv_latency
        # Since send_latency and recv_latency are i.i.d., we can use:
        # E[observed_total_latency] = 2 * E[network_latency] + waitingTime + serviceTime
        # For simplicity in the model, we will use the direct measurement:
        # total_latency = (recv_time - send_time). But we didn't track send_time per probe.
        # Let's adjust: we'll track it.
        send_time = recv_time - send_latency - feedback['waitingTime'] - feedback['serviceTime'] - self._get_network_latency()
        # This is messy. A cleaner way is to have the probe task record its send time.
        # Given framework constraints, let's assume the feedback includes an accurate 'totalLatency'.
        # If not, we must calculate it properly. For this implementation, we assume:
        # The true client-observed latency for the probe is:
        # probe_latency = send_latency + feedback['waitingTime'] + feedback['serviceTime'] + recv_latency
        # We don't control recv_latency, so we estimate total network delay as 2 * send_latency (assuming symmetry).
        estimated_network_delay = 2 * send_latency
        estimated_service_delay = feedback['serviceTime']
        ground_truth_latency = estimated_network_delay + feedback['waitingTime'] + feedback['serviceTime']

        # --- Update the predictive model ---
        model = self.prediction_models[server]
        model.update(estimated_network_delay, estimated_service_delay, ground_truth_latency)
        
        # --- Cache the latest feedback for scheduling ---
        self.latest_probe_feedback[server] = {
            'network_delay': estimated_network_delay,
            'service_time': estimated_service_delay,
            'feedback_raw': feedback
        }

    def _async_probing_loop(self):
        """Background process that probes each server at a (potentially) dynamic rate."""
        while True:
            for server in self.servers:
                env.env.process(self._send_probe(server))
                # Wait before probing the next server (or the same one again in next cycle)
                yield env.env.timeout(10)
            # Wait for a full cycle before starting the next
            yield env.env.timeout(self.base_probe_interval)

    def schedule(self, task):
        """Main scheduling logic: choose the server with the lowest predicted latency."""
        best_server = None
        best_predicted_latency = float('inf')

        for server in self.servers:
            feedback = self.latest_probe_feedback[server]
            if feedback is None:
                # Fallback: if no probe data, use pending requests as a proxy
                score = self.pendingRequestsMap[server]
            else:
                # Use the trained model to predict latency, score is predicted latency actually
                model = self.prediction_models[server]
                score = model.predict(feedback['network_delay'], feedback['service_time'])

            if score < best_predicted_latency:
                best_predicted_latency = score
                best_server = server

        # Log the prediction for monitoring
        if best_server and self.latest_probe_feedback[best_server] is not None:
            fb = self.latest_probe_feedback[best_server]['feedback_raw']
            self.edScoreMonitor.observe(f"{best_server.id} {fb['queueSizeAfter']} {fb['serviceTime']} {best_predicted_latency} {self.pendingRequestsMap[best_server]}")

        # fall back to random
        if best_server is None:
            best_server = random.choice(replicaSet)

        self._send_task(task, best_server)

        # wait for response
        yield env.env.process(task.completionEvent)
        network_delay = self._get_network_latency()
        yield env.env.timeout(network_delay)
        self.onResponseReceived(best_server, task)

    def _send_task(self, task, server):
        """Sends the actual task and updates bookkeeping."""
        self.pendingRequestsMap[server] += 1
        self.taskSentTimeTracker[task] = env.env.now
        self.pendingRequestsMonitor.observe(f"{server.id} {self.pendingRequestsMap[server]}")
        
        latency = self._get_network_latency()
        env.env.process(DeliverMessageWithDelay(self, task, latency, server))

    def onResponseReceived(self, server, task):
        """Callback when a response is received."""
        self.pendingRequestsMap[server] -= 1
        self.pendingRequestsMonitor.observe(f"{server.id} {self.pendingRequestsMap[server]}")

        latency = env.env.now - self.taskSentTimeTracker[task]
        self.latencyTrackerMonitor.observe(f"{server.id} {latency}")
        del self.taskSentTimeTracker[task]