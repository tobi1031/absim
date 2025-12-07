from simpy import Process
import random
import task
import numpy
import env

class Workload(Process):

    def __init__(self, id_, latencyMonitor, clientList,
                 model, model_param, numRequests, signalCount):
        # print("Workload init. id", id_, "latencyMonitor", latencyMonitor, "client count", len(clientList),
        #      "model", model, "model_param", model_param,
        #       "numRequests", numRequests)
        self.id = id_
        self.latencyMonitor = latencyMonitor
        self.clientList = clientList
        self.model = model
        self.model_param = model_param
        self.numRequests = int(numRequests + 1)
        self.leftLevel = 0.9
        self.totalRequest = int(numRequests + 1)
        self.signalCount = signalCount
        self.total = sum(client.demandWeight for client in self.clientList)
        # Simulation.Process.__init__(self, name='Workload' + str(id_))

    # TODO: also need non-uniform client access
    # Need to pin workload to a client
    def run(self):

        taskCounter = 0

        while(self.numRequests > 0):
            if self.numRequests / self.totalRequest < self.leftLevel:
                print(self.leftLevel * 100, "percent done")
                self.leftLevel -= 0.1 
            # naming task by workload_id+taskCounter
            taskToSchedule = task.Task(id_ = "Task" + str(self.id) + "." + str(taskCounter) ,
                                       latencyMonitor = self.latencyMonitor, isProbe = False)
            taskCounter += 1

            # Push out a task...
            clientNode = self.weightedChoice()
            # print("[Workload] id", self.id, "producing task", taskToSchedule.id, "at", env.env.now, "on client", clientNode.id, "numRequests", self.numRequests)

            # print("[Workload.run] id_", self.id, "producing task", taskToSchedule.id, " at", env.env.now, "on client", clientNode.id, "numRequests", self.numRequests)
            clientNode.schedule(taskToSchedule)

            # Simulate client delay
            if (self.model == "poisson"):
                delay = numpy.random.poisson(self.model_param)
                # print("[Workload.run] id_", self.id, "producing task at", env.env.now, "with poisson delay", delay)
                
                yield env.env.timeout(delay)
            # If model is gaussian, add gaussian delay
            # If model is constant, add fixed delay
            if (self.model == "constant"):
                yield env.env.timeout(self.model_param)

            self.numRequests -= 1
        
        for clientNode in self.clientList:
            # print("workload", self.id, "signaling done to", clientNode.id)
            clientNode.signalDone(self.signalCount)

    def weightedChoice(self):
        r = random.uniform(0, self.total)
        upto = 0
        for client in self.clientList:
            if upto + client.demandWeight > r:
                return client
            upto += client.demandWeight
        assert False, "Shouldn't get here"
