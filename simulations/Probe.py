import task
import env 
import constants
import random
from DeliverMessage import DeliverMessageWithDelay


class Probe:
    def __init__(self, client, replica):
        self.client = client
        self.replica = replica
    
    def sendProbe(self):
        """
        Sends a probe request to the server and waits for its response.
        Returns the feedback dictionary from the server.
        """
        probe_task = task.Task(
            id_=str(self.client.id) + "-" + str(self.replica.id) + "-" + str(env.env.now),
            latencyMonitor=None,
            isProbe=True
        )

        # send probe
        # network latency 
        send_delay = constants.NW_LATENCY_BASE + \
            random.normalvariate(constants.NW_LATENCY_MU,
                                 constants.NW_LATENCY_SIGMA)
        messageProcess = DeliverMessageWithDelay()
        env.env.process(messageProcess.run(probe_task, send_delay, self.replica))

        # wait for response
        yield probe_task.completionEvent
        receive_delay = constants.NW_LATENCY_BASE + \
            random.normalvariate(constants.NW_LATENCY_MU,
                                 constants.NW_LATENCY_SIGMA)
        yield env.env.timeout(receive_delay)

        # analyze response
        metric = probe_task.completionEvent.value
        return metric
# metric structure: 
# {"queueSizeBefore": int, "queueSizeAfter": int, "waitingTime": float, "serviceTime": float}
        


        
