from simpy import Process
import random
import numpy
import constants
import task
import math
import env 
from DeliverMessage import DeliverMessageWithDelay

from yunomi.stats.exp_decay_sample import ExponentiallyDecayingSample


class C3Client():
    def __init__(self, id_, serverList, replicaSelectionStrategy,
                 accessPattern, replicationFactor, backpressure,
                 shadowReadRatio, rateInterval,
                 cubicC, cubicSmax, cubicBeta, hysterisisFactor,
                 demandWeight):
        self.id = id_
        self.serverList = serverList
        self.accessPattern = accessPattern
        self.replicationFactor = replicationFactor
        self.REPLICA_SELECTION_STRATEGY = replicaSelectionStrategy
        # Initialize our custom monitors
        from monitor import Monitor
        self.pendingRequestsMonitor = Monitor(name="PendingRequests")
        self.latencyTrackerMonitor = Monitor(name="ResponseHandler")
        self.rateMonitor = Monitor(name="AlphaMonitor")
        self.receiveRateMonitor = Monitor(name="ReceiveRateMonitor")
        self.tokenMonitor = Monitor(name="TokenMonitor")
        self.edScoreMonitor = Monitor(name="edScoreMonitor")
        self.chooseErrorRateMonitor = Monitor(name="chooseErrorRateMonitor")
        self.chooseErrorCount = 0
        self.totalCount = 0
        # self.backpressure = backpressure    # True/False
        self.backpressure = False
        # self.shadowReadRatio = shadowReadRatio
        self.shadowReadRatio = 0
        self.demandWeight = demandWeight

        print("Client.__init__ id_", id_, "serverCount", len(serverList),
              "replicaSelectionStrategy", replicaSelectionStrategy,
              "accessPattern", accessPattern, "replicationFactor", replicationFactor,
              "backpressure", self.backpressure, "shadowReadRatio", self.shadowReadRatio,
              "rateInterval", rateInterval, "cubicC", cubicC, "cubicSmax", cubicSmax,
              "cubicBeta", cubicBeta, "hysterisisFactor", hysterisisFactor,
              "demandWeight", demandWeight)

        # Book-keeping and metrics to be recorded follow...

        # Number of outstanding requests at the client
        self.pendingRequestsMap = {node: 0 for node in serverList}

        # Number of outstanding requests times oracle-service time of replica
        self.pendingXserviceMap = {node: 0 for node in serverList}

        # Last-received response time of server
        self.responseTimesMap = {node: 0 for node in serverList}

        # Used to track response time from the perspective of the client
        self.taskSentTimeTracker = {}
        self.taskArrivalTimeTracker = {}

        # Record waiting and service times as relayed by the server
        self.expectedDelayMap = {node: {} for node in serverList}
        self.lastSeen = {node: 0 for node in serverList}

        # Rate limiters per replica
        self.rateLimiters = {node: RateLimiter("RL-%s" % node.id,
                                               self, 50, rateInterval)
                             for node in serverList}
        self.lastRateDecrease = {node: 0 for node in serverList}
        self.valueOfLastDecrease = {node: 10 for node in serverList}
        self.receiveRate = {node: ReceiveRate("RL-%s" % node.id, rateInterval)
                            for node in serverList}
        self.lastRateIncrease = {node: 0 for node in serverList}
        self.rateInterval = rateInterval

        # Parameters for congestion control
        self.cubicC = cubicC
        self.cubicSmax = cubicSmax
        self.cubicBeta = cubicBeta
        self.hysterisisFactor = hysterisisFactor

        # Backpressure related initialization
        if (backpressure is True):
            self.backpressureSchedulers = \
                {node: BackpressureScheduler("BP-%s" % node.id, self)
                 for node in serverList}
            for node in serverList:
                env.env.process(self.backpressureSchedulers[node].run())

        # ds-metrics
        if (replicaSelectionStrategy == "ds"):
            self.latencyEdma = {node: ExponentiallyDecayingSample(100,
                                                                  0.75,
                                                                  env.env.now)
                                for node in serverList}
            self.dsScores = {node: 0 for node in serverList}
            for node, rateLimiter in self.rateLimiters.items():
                ds = DynamicSnitch(self, 100)
                env.env.process(ds.run())

        self.signalCount = 0
        self.keepProbing = True

        # Add round-robin counter for round-robin scheduling
        self.roundRobinCounter = 0

    def signalDone(self, signalCount):
        self.signalCount += 1
        if(self.signalCount) == signalCount:
            self.keepProbing = False
    def clock(self):
        '''
            Convert to seconds because that's what the
            ExponentiallyDecayingSample
            assumes. Else, the internal Math.exp overflows.
        '''
        return env.env.now/1000.0

    def schedule(self, task, replicaSet=None):
        # replicaSet = self.serverList
        replicaToServe = None
        firstReplicaIndex = None

        # Pick a random node and it's next RF - 1 number of neighbours
        if (self.accessPattern == "uniform"):
            firstReplicaIndex = random.randint(0, len(self.serverList) - 1)
        elif(self.accessPattern == "zipfian"):
            firstReplicaIndex = numpy.random.zipf(1.5) % len(self.serverList)

        if (replicaSet is None):
            replicaSet = [self.serverList[i % len(self.serverList)]
                          for i in range(firstReplicaIndex,
                                         firstReplicaIndex +
                                         self.replicationFactor)]
        startTime = env.env.now
        self.taskArrivalTimeTracker[task] = startTime

        if(self.backpressure is False):
            sortedReplicaSet = self.sort(replicaSet)
            replicaToServe = sortedReplicaSet[0]

            value = [str(server.serviceTime)+' ' for server in sortedReplicaSet]
            if replicaToServe.serviceTime != min(x.serviceTime for x in sortedReplicaSet):
                self.chooseErrorCount += 1
            self.totalCount += 1
            self.chooseErrorRateMonitor.observe(value = ' '.join(value) + ' ' + str(replicaToServe.serviceTime) + ' ' + str(self.chooseErrorCount/self.totalCount))
            # print("service rate list", value, "choose ", replicaToServe.serviceTime, "error rate", self.chooseErrorCount/self.totalCount)


            self.sendRequest(task, replicaToServe)
            # 记得设置为0
            self.maybeSendShadowReads(replicaToServe, replicaSet)
        else:
            self.backpressureSchedulers[replicaSet[0]].enqueue(task, replicaSet)

    def sendRequest(self, task, replicaToServe):
        delay = constants.get_nw_latency()
        # print("[Client.sendRequest]", self.id, "sending task", task.id, "to replicaToServe", replicaToServe.id,
            #   ", network delay", delay, ", issue at time", env.env.now)
        # Immediately send out request
        messageDeliveryProcess = DeliverMessageWithDelay()
        env.env.process(messageDeliveryProcess.run(task, delay, replicaToServe))

        responseHandler = ResponseHandler()
        env.env.process(responseHandler.run(self, task, replicaToServe))
        # print("[Client.sendRequest] id_", self.id, "task", task.id, "replicaToServe", replicaToServe.id,"responseHandler Started at", env.env.now)

        # Book-keeping for metrics
        self.pendingRequestsMap[replicaToServe] += 1
        self.pendingXserviceMap[replicaToServe] = \
            (1 + self.pendingRequestsMap[replicaToServe]) \
            * replicaToServe.serviceTime
        self.pendingRequestsMonitor.observe(
            "%s %s" % (replicaToServe.id,
                       self.pendingRequestsMap[replicaToServe]))
        self.taskSentTimeTracker[task] = env.env.now

    def sort(self, originalReplicaSet):

        replicaSet = originalReplicaSet[0:]

        if(self.REPLICA_SELECTION_STRATEGY == "random"):
            # print("random picking")
            # Pick a random node for the request.
            # Represents SimpleSnitch + uniform request access.
            # Ignore scores and everything else.
            random.shuffle(replicaSet)

        elif(self.REPLICA_SELECTION_STRATEGY == "pending"):
            # Sort by number of pending requests
            replicaSet.sort(key=self.pendingRequestsMap.get)
        elif(self.REPLICA_SELECTION_STRATEGY == "response_time"):
            # Sort by response times
            replicaSet.sort(key=self.responseTimesMap.get)
        elif(self.REPLICA_SELECTION_STRATEGY == "weighted_response_time"):
            # Weighted random proportional to response times
            m = {}
            for each in replicaSet:
                if ("serviceTime" not in self.expectedDelayMap[each]):
                    m[each] = 0.0
                else:
                    m[each] = self.expectedDelayMap[each]["serviceTime"]
            replicaSet.sort(key=m.get)
            total = sum(map(lambda x: self.responseTimesMap[x], replicaSet))
            selection = random.uniform(0, total)
            cumSum = 0
            nodeToSelect = None
            i = 0
            if (total != 0):
                for entry in replicaSet:
                    cumSum += self.responseTimesMap[entry]
                    if (selection < cumSum):
                        nodeToSelect = entry
                        break
                    i += 1
                assert nodeToSelect is not None

                replicaSet[0], replicaSet[i] = replicaSet[i], replicaSet[0]
        elif(self.REPLICA_SELECTION_STRATEGY == "primary"):
            pass
        elif(self.REPLICA_SELECTION_STRATEGY == "pendingXserviceTime"):
            # Sort by response times * client-local-pending-requests
            replicaSet.sort(key=self.pendingXserviceMap.get)
        elif(self.REPLICA_SELECTION_STRATEGY == "clairvoyant"):
            # Sort by response times * pending-requests
            oracleMap = {replica: (1 + len(replica.queueResource.activeQ
                                   + replica.queueResource.waitQ))
                         * replica.serviceTime
                         for replica in originalReplicaSet}
            replicaSet.sort(key=oracleMap.get)
        elif(self.REPLICA_SELECTION_STRATEGY == "expDelay"): # 这个才是C3
            sortMap = {}
            for replica in originalReplicaSet:
                sortMap[replica] = self.computeExpectedDelay(replica)
            replicaSet.sort(key=sortMap.get)
        elif(self.REPLICA_SELECTION_STRATEGY == "ds"):
            firstNode = replicaSet[0]
            firstNodeScore = self.dsScores[firstNode]
            badnessThreshold = 0.0

            if (firstNodeScore != 0.0):
                for node in replicaSet[1:]:
                    newNodeScore = self.dsScores[node]
                    if ((firstNodeScore - newNodeScore)/firstNodeScore
                       > badnessThreshold):
                        replicaSet.sort(key=self.dsScores.get)
        elif(self.REPLICA_SELECTION_STRATEGY == "round_robin"):
            # Round-robin scheduling - select the next server in rotation
            selected_index = self.roundRobinCounter % len(replicaSet)
            self.roundRobinCounter += 1
            # Move the selected server to the front
            replicaSet[0], replicaSet[selected_index] = replicaSet[selected_index], replicaSet[0]
        else:
            print(self.REPLICA_SELECTION_STRATEGY)
            assert False, "REPLICA_SELECTION_STRATEGY isn't set or is invalid"

        return replicaSet


    def computeExpectedDelay(self, replica):
        total = 0
        if (len(self.expectedDelayMap[replica]) != 0):
            metricMap = self.expectedDelayMap[replica]
            twiceNetworkLatency = metricMap["nw"]
            theta = (1 + self.pendingRequestsMap[replica]
                     * constants.NUMBER_OF_CLIENTS
                     + metricMap["queueSizeAfter"])
            total += (twiceNetworkLatency +
                      ((theta ** 3) * (metricMap["serviceTime"])))
            self.edScoreMonitor.observe("%s %s %s %s %s" %
                                        (replica.id,
                                         metricMap["queueSizeAfter"],
                                         metricMap["serviceTime"],
                                         theta,
                                         total))
        else:
            return 0
        return total

    # 不应该使用
    def maybeSendShadowReads(self, replicaToServe, replicaSet):
        if (random.uniform(0, 1.0) < self.shadowReadRatio):
            for replica in replicaSet:
                if (replica is not replicaToServe):
                    shadowReadTask = task.Task("ShadowRead", None)
                    self.taskArrivalTimeTracker[shadowReadTask] =\
                        env.env.now
                    self.taskSentTimeTracker[shadowReadTask] = env.env.now
                    self.sendRequest(shadowReadTask, replica)
                    self.rateLimiters[replica].forceUpdates()

    def updateEma(self, replica, metricMap):
        alpha = 0.9
        if (len(self.expectedDelayMap[replica]) == 0):
            self.expectedDelayMap[replica] = metricMap
            return

        for metric in metricMap:
            self.expectedDelayMap[replica][metric] \
                = alpha * metricMap[metric] + (1 - alpha) \
                * self.expectedDelayMap[replica][metric]

    # 不应该使用
    def updateRates(self, replica, metricMap, task):
        # Cubic Parameters go here
        # beta = 0.2
        # C = 0.000004
        # Smax = 10
        beta = self.cubicBeta
        C = self.cubicC
        Smax = self.cubicSmax
        hysterisisFactor = self.hysterisisFactor
        currentSendingRate = self.rateLimiters[replica].rate
        currentReceiveRate = self.receiveRate[replica].getRate()

        if (currentSendingRate < currentReceiveRate):
            # This means that we need to bump up our own rate.
            # For this, increase the rate according to a cubic
            # window. Rmax is the sending-rate at which we last
            # observed a congestion event. We grow aggressively
            # towards this point, and then slow down, stabilise,
            # and then advance further up. Every rate
            # increase is capped by Smax.
            T = env.env.now - self.lastRateDecrease[replica]
            self.lastRateIncrease[replica] = env.env.now
            Rmax = self.valueOfLastDecrease[replica]

            newSendingRate = C * (T - (Rmax * beta/C)**(1.0/3.0))**3 + Rmax

            if (newSendingRate - currentSendingRate > Smax):
                self.rateLimiters[replica].rate += Smax
            else:
                self.rateLimiters[replica].rate = newSendingRate
        elif (currentSendingRate > currentReceiveRate
              and env.env.now - self.lastRateIncrease[replica]
              > self.rateInterval * hysterisisFactor):
            # The hysterisis factor in the condition is to ensure
            # that the receive-rate measurements have enough time
            # to adapt to the updated rate.

            # So we're in here now, which means we need to back down.
            # Multiplicatively decrease the rate by a factor of beta.
            self.valueOfLastDecrease[replica] = currentSendingRate
            self.rateLimiters[replica].rate *= beta
            self.rateLimiters[replica].rate = \
                max(self.rateLimiters[replica].rate, 0.0001)
            self.lastRateDecrease[replica] = env.env.now

        assert (self.rateLimiters[replica].rate > 0)
        alphaObservation = (replica.id,
                            self.rateLimiters[replica].rate)
        receiveRateObs = (replica.id,
                          self.receiveRate[replica].getRate())
        self.rateMonitor.observe("%s %s" % alphaObservation)
        self.receiveRateMonitor.observe("%s %s" % receiveRateObs)


class ResponseHandler(Process):
    def __init__(self):
        None
        # Simulation.Process.__init__(self, name='ResponseHandler')

    def run(self, client, task, replicaThatServed):
        # yield Simulation.hold, self,
        yield task.completionEvent

        delay = constants.get_nw_latency()
        # print("[ResponseHandler] task", task.id, "sent back from", replicaThatServed.id, "to client", client.id, "with network delay", delay)
        yield env.env.timeout(delay)

        # OMG request completed. Time for some book-keeping
        client.pendingRequestsMap[replicaThatServed] -= 1
        client.pendingXserviceMap[replicaThatServed] = \
            (1 + client.pendingRequestsMap[replicaThatServed]) \
            * replicaThatServed.serviceTime

        client.pendingRequestsMonitor.observe(
            "%s %s" % (replicaThatServed.id,
                       client.pendingRequestsMap[replicaThatServed]))

        client.responseTimesMap[replicaThatServed] = \
            env.env.now - client.taskSentTimeTracker[task]
        client.latencyTrackerMonitor\
              .observe("%s %s" % (replicaThatServed.id,
                       env.env.now - client.taskSentTimeTracker[task]))
        # metricMap = task.completionEvent.signalparam
        metricMap = task.completionEvent.value
        metricMap["responseTime"] = client.responseTimesMap[replicaThatServed]
        metricMap["nw"] = metricMap["responseTime"] - metricMap["serviceTime"]
        # print("[ResponseHandler] client", client.id, "received", task.id, "metricMap", metricMap)
        client.updateEma(replicaThatServed, metricMap)
        client.receiveRate[replicaThatServed].add(1)

        # Backpressure related book-keeping
        if (client.backpressure):
            client.updateRates(replicaThatServed, metricMap, task)

        client.lastSeen[replicaThatServed] = env.env.now

        if (client.REPLICA_SELECTION_STRATEGY == "ds"):
            client.latencyEdma[replicaThatServed]\
                  .update(metricMap["responseTime"])

        del client.taskSentTimeTracker[task]
        del client.taskArrivalTimeTracker[task]

        # Does not make sense to record shadow read latencies
        # as a latency measurement
        # if (task.latencyMonitor is not None):
        #     task.latencyMonitor.observe("%s %s" %
        #                                 (env.env.now - task.start,
        #                                  client.id))

     


class BackpressureScheduler(Process):
    def __init__(self, id_, client):
        self.id = id_
        self.backlogQueue = []
        self.client = client
        self.count = 0
        # self.backlogReadyEvent = Simulation.SimEvent("BacklogReady")
        self.backlogReadyEvent = env.env.event()
        # Simulation.Process.__init__(self, name='BackpressureScheduler')

    def run(self):
        while(1):
            # yield Simulation.hold, self,

            if (len(self.backlogQueue) != 0):
                task, replicaSet = self.backlogQueue[0]
                sortedReplicaSet = self.client.sort(replicaSet)
                sent = False
                minDurationToWait = 1e10   # arbitrary large value
                minReplica = None
                for replica in sortedReplicaSet:
                    currentTokens = self.client.rateLimiters[replica].tokens
                    self.client.tokenMonitor.observe("%s %s"
                                                     % (replica.id,
                                                        currentTokens))
                    durationToWait = \
                        self.client.rateLimiters[replica].tryAcquire()
                    if (durationToWait == 0):
                        assert self.client.rateLimiters[replica].tokens >= 1
                        self.backlogQueue.pop(0)
                        self.client.sendRequest(task, replica)
                        self.client.maybeSendShadowReads(replica, replicaSet)
                        sent = True
                        self.client.rateLimiters[replica].update()
                        break
                    else:
                        if durationToWait < minDurationToWait:
                            minDurationToWait = durationToWait
                            minReplica = replica
                        assert self.client.rateLimiters[replica].tokens < 1

                if (not sent):
                    # Backpressure mode. Wait for the least amount of time
                    # necessary until at least one rate limiter is expected
                    # to be available
                    yield env.env.timeout(minDurationToWait)
                    # NOTE: In principle, these 2 lines below would not be
                    # necessary because the rate limiter would have exactly 1
                    # token after minDurationWait. However, due to
                    # floating-point arithmetic precision we might not have 1
                    # token and this would cause the simulation to enter an
                    # almost infinite loop. These 2 lines by-pass this problem.
                    self.client.rateLimiters[minReplica].tokens = 1
                    self.client.rateLimiters[minReplica].lastSent = env.env.now
                    minReplica = None
            else:
                yield self.backlogReadyEvent
                self.backlogReadyEvent = env.env.event()

    def enqueue(self, task, replicaSet):
        self.backlogQueue.append((task, replicaSet))
        self.backlogReadyEvent.succeed()  # Changed from signal() to succeed()


class RateLimiter():
    def __init__(self, id_, client, maxTokens, rateInterval):
        self.id = id_
        self.rate = 5.0
        self.lastSent = 0
        self.client = client
        self.tokens = 0
        self.rateInterval = rateInterval
        self.maxTokens = maxTokens

    # These updates can be forced due to shadowReads
    def update(self):
        self.lastSent = env.env.now
        self.tokens -= 1

    def tryAcquire(self):
        tokens = min(self.maxTokens, self.tokens
                     + self.rate/float(self.rateInterval)
                     * (env.env.now - self.lastSent))
        if (tokens >= 1):
            self.tokens = tokens
            return 0
        else:
            assert self.tokens < 1
            timetowait = (1 - tokens) * self.rateInterval/self.rate
            return timetowait

    def forceUpdates(self):
        self.tokens -= 1

    def getTokens(self):
        return min(self.maxTokens, self.tokens
                   + self.rate/float(self.rateInterval)
                   * (env.env.now - self.lastSent))


class ReceiveRate():
    def __init__(self, id, interval):
        self.rate = 10
        self.id = id
        self.interval = int(interval)
        self.last = 0
        self.count = 0

    def getRate(self):
        self.add(0)
        return self.rate

    def add(self, requests):
        now = int(env.env.now/self.interval)
        if (now - self.last < self.interval):
            self.count += requests
            if (now > self.last):
                # alpha = (now - self.last)/float(self.interval)
                alpha = 0.9
                self.rate = alpha * self.count + (1 - alpha) * self.rate
                self.last = now
                self.count = 0
        else:
            self.rate = self.count
            self.last = now
            self.count = 0


class DynamicSnitch(Process):
    '''
    Model for Cassandra's native dynamic snitching approach
    '''
    def __init__(self, client, snitchUpdateInterval):
        self.SNITCHING_INTERVAL = snitchUpdateInterval
        self.client = client
        # Simulation.Process.__init__(self, name='DynamicSnitch')

    def run(self):
        # Start each process with a minor delay

        while(1):
            yield env.env.timeout(self.SNITCHING_INTERVAL)

            # Adaptation of DynamicEndpointSnitch algorithm
            maxLatency = 1.0
            maxPenalty = 1.0
            latencies = [entry.get_snapshot().get_median()
                         for entry in self.client.latencyEdma.values()]
            latenciesGtOne = [latency for latency in latencies if latency > 1.0]
            if (len(latencies) == 0):  # nothing to see here
                continue
            maxLatency = max(latenciesGtOne) if len(latenciesGtOne) > 0 else 1.0
            penalties = {}
            for peer in self.client.serverList:
                penalties[peer] = self.client.lastSeen[peer]
                penalties[peer] = env.env.now - penalties[peer]
                if (penalties[peer] > self.SNITCHING_INTERVAL):
                    penalties[peer] = self.SNITCHING_INTERVAL

            penaltiesGtOne = [penalty for penalty in penalties.values()
                              if penalty > 1.0]
            maxPenalty = max(penalties.values()) \
                if len(penaltiesGtOne) > 0 else 1.0

            for peer in self.client.latencyEdma:
                score = self.client.latencyEdma[peer] \
                            .get_snapshot() \
                            .get_median() / float(maxLatency)

                if (peer in penalties):
                    score += penalties[peer] / float(maxPenalty)
                else:
                    score += 1
                assert score >= 0 and score <= 2.0
                self.client.dsScores[peer] = score
