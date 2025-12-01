from simpy import Process
import env

class DeliverMessageWithDelay(Process):
    def __init__(self):
        None
        # Simulation.Process.__init__(self, name='DeliverMessageWithDelay')

    def run(self, task, delay, replicaToServe):
        yield env.env.timeout(delay)
        replicaToServe.enqueueTask(task)