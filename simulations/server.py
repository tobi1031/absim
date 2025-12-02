from simpy import PreemptiveResource, Process, Interrupt
import math
import random
import sys
import env
from monitor import Monitor


class Server():
    """A representation of a physical server that holds resources"""
    def __init__(self, id_, resourceCapacity,
                 serviceTime, serviceTimeModel,
                 probeCostFraction):
        print("Server.__init__ id_", id_, "resourceCapacity", resourceCapacity,
              "serviceTime", serviceTime, "serviceTimeModel", serviceTimeModel)
        self.id = id_
        self.serviceTime = serviceTime
        self.serviceTimeModel = serviceTimeModel
        self.probeCostFraction = probeCostFraction
        self.queueResource = PreemptiveResource(env=env.env, capacity=resourceCapacity)
        # Custom monitors to replace waitMon and actMon
        self.waitMon = Monitor(name="WaitMon")
        self.actMon = Monitor(name="ActMon")
        # self.serverRRMonitor = Simulation.Monitor(name="ServerMonitor")
        self.serverRRMonitor = Monitor(name="ServerMonitor")

    def enqueueTask(self, task):
        executor = Executor(self, task)
        self.serverRRMonitor.observe(1)
        env.env.process(executor.run())

    def getServiceTime(self):
        serviceTime = 0.0
        if (self.serviceTimeModel == "random.expovariate"):
            serviceTime = random.expovariate(1.0/(self.serviceTime))
        elif (self.serviceTimeModel == "constant"):
            serviceTime = self.serviceTime
        elif(self.serviceTimeModel == "math.sin"):
            serviceTime = self.serviceTime \
                + self.serviceTime \
                * math.sin(1 + env.env.now/100)
        else:
            print("Unknown service time model")
            sys.exit(-1)

        return serviceTime


class Executor(Process):

    def __init__(self, server, task):
        self.server = server
        self.task = task
        # Simulation.Process.__init__(self, name='Executor')

    def run(self):

        start = env.env.now
        queueSizeBefore = len(self.server.queueResource.queue)
        # print("[Executor.run] server", self.server.id, "executing task", self.task.id, 
        #     "start at time", start, "isProbe", self.task.isProbe)
        try:
            with self.server.queueResource.request(priority=[10 if self.task.isProbe else 20], preempt=self.task.isProbe) as req:
                yield req # wait for acess
                waitTime = env.env.now - start         # W_i
                # Record wait time in our custom waitMon
                self.server.waitMon.observe(waitTime, env.env.now)
                factor = self.server.probeCostFraction if self.task.isProbe else 1.0
                serviceTime = self.server.getServiceTime()  # Mu_i
                # Record service time in our custom actMon
                self.server.actMon.observe(serviceTime, env.env.now)
                # print("service time", serviceTime, "factor", factor)
                yield env.env.timeout(serviceTime * factor)
                print("[Executor.run] server", self.server.id, "execucated task", self.task.id, 
                    "done, isProbe", self.task.isProbe, "wait time", waitTime, "service time", serviceTime, 
                    "queue size before", queueSizeBefore, "queue size after", len(self.server.queueResource.queue),
                    ",start at time", start, "end at time", env.env.now)
        except Interrupt:
            # Handle preemption gracefully
            print("[Executor.run] server", self.server.id, "task", self.task.id, 
                "was preempted at time", env.env.now)
            # Still need to complete the task with some default values
            waitTime = env.env.now - start
            serviceTime = 0  # No service time if preempted
            queueSizeAfter = len(self.server.queueResource.queue)
            self.task.sigTaskComplete({"waitingTime": waitTime,
                                       "serviceTime": serviceTime,
                                       "queueSizeBefore": queueSizeBefore,
                                       "queueSizeAfter": queueSizeAfter})
            return

        queueSizeAfter = len(self.server.queueResource.queue)
        self.task.sigTaskComplete({"waitingTime": waitTime,
                                   "serviceTime": serviceTime,
                                   "queueSizeBefore": queueSizeBefore,
                                   "queueSizeAfter": queueSizeAfter})
