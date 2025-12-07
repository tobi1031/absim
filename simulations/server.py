from simpy import PreemptiveResource, PriorityResource, Process, Interrupt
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
        # print("Server.__init__ id_", id_, "resourceCapacity", resourceCapacity,
            #   "serviceTime", serviceTime, "serviceTimeModel", serviceTimeModel)
        self.id = id_
        self.serviceTime = serviceTime
        self.serviceTimeModel = serviceTimeModel
        self.probeCostFraction = probeCostFraction
        self.queueResource = PriorityResource(env=env.env, capacity=resourceCapacity)
        # Custom monitors to replace waitMon and actMon
        self.waitMon = Monitor(name="WaitMon")
        self.actMon = Monitor(name="ActMon")
        # self.serverRRMonitor = Simulation.Monitor(name="ServerMonitor")
        self.serverRRMonitor = Monitor(name="ServerMonitor")
        self.utilizationMonitor = Monitor(name="UtilizationMonitor")
        self.real_time_wait_time = 0

        self.last_arrive_timestamp = 0
        self.real_time_arrive_interval = 0
        self.real_time_service_time = self.serviceTime
        self.real_time_utilization = 0


    def enqueueTask(self, task):
        if not task.isProbe:
            # 
            arrive_interval = env.env.now - self.last_arrive_timestamp
            self.real_time_arrive_interval = 0.3 * self.real_time_arrive_interval + 0.7 * arrive_interval
            self.last_arrive_timestamp = env.env.now
        executor = Executor(self, task)
        self.serverRRMonitor.observe(1)
        env.env.process(executor.run())

    def getServiceTime(self):
        serviceTime = 0.0
        if (self.serviceTimeModel == "random.expovariate"):
            # expectation of exponential distribution is 1/lambda
            # we wanna get expectation of service time, so set lambda to 1 / serviceTime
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

    def run(self):
        start = env.env.now
        queueSizeBefore = len(self.server.queueResource.queue) - self.server.queueResource.count
        if queueSizeBefore < 0:
            queueSizeBefore = 0

        with self.server.queueResource.request(priority=[10 if self.task.isProbe else 20]) as req:
            yield req # wait for acess
            waitTime = env.env.now - start         # W_i
            # Record wait time in our custom waitMon
            self.server.waitMon.observe(waitTime, env.env.now)
            factor = self.server.probeCostFraction if self.task.isProbe else 1.0
            serviceTime = self.server.getServiceTime()
            # Record service time in our custom actMon
            if not self.task.isProbe:
                self.server.real_time_service_time = 0.3 * self.server.real_time_service_time + 0.7 * serviceTime
                self.server.real_time_wait_time = 0.2 * self.server.real_time_wait_time + 0.8 * waitTime

                # utilization =  self.server.real_time_service_time / self.server.real_time_arrive_interval 
                # self.server.real_time_utilization = 0.2 * self.server.real_time_utilization + 0.8 * (utilization)

                self.server.real_time_utilization = self.server.real_time_service_time / \
                                                    (self.server.real_time_arrive_interval * self.server.queueResource.capacity)
                self.server.utilizationMonitor.observe(self.server.real_time_utilization)
                self.server.actMon.observe(serviceTime)
            # print("service time", serviceTime, "factor", factor)
            yield env.env.timeout(serviceTime * factor)

        queueSizeAfter = len(self.server.queueResource.queue) - self.server.queueResource.count
        if queueSizeAfter < 0:
            queueSizeAfter = 0
        # if not self.task.isProbe:
        #     print("server", self.server.id, "task", self.task.id, 
        #           "completed, utilization", self.server.real_time_utilization,
        #           "real time arrive interval", self.server.real_time_arrive_interval,
        #           "real time service time", self.server.real_time_service_time,
        #           "task service time", serviceTime,
        #           "service time param", self.server.serviceTime,
        #           "real time wait time", self.server.real_time_wait_time)
        self.task.sigTaskComplete({"waitingTime": waitTime if not self.task.isProbe else self.server.real_time_wait_time,
                                #    "serviceTime": serviceTime if not self.task.isProbe else self.server.real_time_service_time,
                                "serviceTime": self.server.real_time_service_time,
                                #    "serviceTime": serviceTime,
                                   "queueSizeBefore": queueSizeBefore,
                                   "queueSizeAfter": queueSizeAfter,
                                   "utilization": self.server.real_time_utilization})
