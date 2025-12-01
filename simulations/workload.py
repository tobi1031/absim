from simpy import Process
import random
import task
import numpy
import env

class Workload(Process):

    def __init__(self, id_, latencyMonitor, clientList,
                 model, model_param, numRequests):
        print("Workload.__init__ id_", id_, "latencyMonitor", latencyMonitor, "client count", len(clientList),
             "model", model, "model_param", model_param,
              "numRequests", numRequests)
        self.id = id_
        self.latencyMonitor = latencyMonitor
        self.clientList = clientList
        self.model = model
        self.model_param = model_param
        self.numRequests = numRequests
        self.total = sum(client.demandWeight for client in self.clientList)
        # Simulation.Process.__init__(self, name='Workload' + str(id_))

    # TODO: also need non-uniform client access
    # Need to pin workload to a client
    def run(self):

        taskCounter = 0

        while(self.numRequests != 0):
            # 不理解这个没有指定时长的会得到什么
            # yield Simulation.hold, self,

            taskToSchedule = task.Task("Task" + str(self.id) + "." + str(taskCounter) ,
                                       self.latencyMonitor)
            taskCounter += 1

            # Push out a task...
            clientNode = self.weightedChoice()

            # print("[Workload.run] id_", self.id, "producing task", taskToSchedule.id, " at", env.env.now, "on client", clientNode.id, "numRequests", self.numRequests)
            clientNode.schedule(taskToSchedule)

            # Simulate client delay
            if (self.model == "poisson"):
                # print("[Workload.run] id_", self.id, "producing task at", env.env.now, "with poisson delay", numpy.random.poisson(self.model_param))
                yield env.env.timeout(numpy.random.poisson(self.model_param))
            # If model is gaussian, add gaussian delay
            # If model is constant, add fixed delay
            if (self.model == "constant"):
                yield env.env.timeout(self.model_param)

            self.numRequests -= 1

    def weightedChoice(self):
        r = random.uniform(0, self.total)
        upto = 0
        for client in self.clientList:
            if upto + client.demandWeight > r:
                return client
            upto += client.demandWeight
        assert False, "Shouldn't get here"
