from simpy import Process
import random
import env

class MuUpdater(Process):

    def __init__(self, server, intervalParam, serviceTime, rateChangeFactor):
        self.server = server
        self.intervalParam = intervalParam
        self.serviceTime = serviceTime # raw servive time
        self.rateChangeFactor = rateChangeFactor
        # Simulation.Process.__init__(self, name='MuUpdater')

    def run(self):
        while(1):
            # uniform distribution，均匀分布。实际上就是0.5的概率
            if (random.uniform(0, 1.0) >= 0.5): # unchanged
                rate = 1/float(self.serviceTime)
                self.server.serviceTime = 1/float(rate)
            else: # change to 1 / (1 + rateChangeFactor) * serviceTime
                # 这里其实是rate变大，其实是变快了
                rate = 1/float(self.serviceTime)
                rate += self.rateChangeFactor * rate
                self.server.serviceTime = 1/float(rate)
            # print("timestamp", env.env.now, "server", self.server.id, "serviceTime changed to", self.server.serviceTime, "base service time", self.serviceTime)
            yield env.env.timeout(self.intervalParam)
