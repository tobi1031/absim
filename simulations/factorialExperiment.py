from simpy import Process
import server
import workload
import argparse
import random
import constants
import numpy
import sys
import muUpdater
from monitor import Monitor
import env
import time
from client_types import create_client

# global state
# 必须确保这里是一个可变对象
# env = {"env": Environment()}


def printMonitorTimeSeriesToFile(fileDesc, prefix, monitor):
    for entry in monitor:
        fileDesc.write("%s %s %s\n" % (prefix, entry[0], entry[1]))


def runExperiment(args):
    print("setting up environment")
    # Set the random seed
    random.seed(args.seed)
    numpy.random.seed(args.seed)


    servers = []
    clients = []
    workloadGens = []

    constants.NW_LATENCY_BASE = args.nwLatencyBase
    constants.NW_LATENCY_MU = args.nwLatencyMu
    constants.NW_LATENCY_SIGMA = args.nwLatencySigma
    constants.NUMBER_OF_CLIENTS = args.numClients

    assert args.expScenario != ""

    serviceRatePerServer = []
    print(f"creating {args.numServers} servers with resource capacity {args.serverConcurrency} and service time {args.serviceTime} service model {args.serviceTimeModel}")
    if (args.expScenario == "base"):
        # Start the servers
        for i in range(args.numServers):
            serv = server.Server(i,
                                 resourceCapacity=args.serverConcurrency,
                                 serviceTime=(args.serviceTime),
                                 serviceTimeModel=args.serviceTimeModel,
                                 probeCostFraction=args.probeCostFraction)
            servers.append(serv)
    elif(args.expScenario == "multipleServiceTimeServers"):
      # Start the servers
        for i in range(args.numServers):
            serv = server.Server(i,
                                 resourceCapacity=args.serverConcurrency,
                                 serviceTime=((i + 1) * args.serviceTime),
                                 serviceTimeModel=args.serviceTimeModel,
                                 probeCostFraction=args.probeCostFraction)
            servers.append(serv)
    elif(args.expScenario == "heterogenousStaticServiceTimeScenario"):

        assert args.slowServerFraction >= 0 and args.slowServerFraction < 1.0
        assert args.slowServerSlowness >= 0 and args.slowServerSlowness < 1.0
        assert not (args.slowServerSlowness == 0
                    and args.slowServerFraction != 0)
        assert not (args.slowServerSlowness != 0
                    and args.slowServerFraction == 0)

        if(args.slowServerFraction > 0.0):
            slowServerRate = (args.serverConcurrency *
                              1/float(args.serviceTime)) *\
                args.slowServerSlowness
            numSlowServers = int(args.slowServerFraction * args.numServers)
            slowServerRates = [slowServerRate] * numSlowServers

            numFastServers = args.numServers - numSlowServers
            totalRate = (args.serverConcurrency *
                         1/float(args.serviceTime) * args.numServers)
            fastServerRate = (totalRate - sum(slowServerRates))\
                / float(numFastServers)
            fastServerRates = [fastServerRate] * numFastServers
            serviceRatePerServer = slowServerRates + fastServerRates
        else:
            serviceRatePerServer = [args.serverConcurrency *
                                    1/float(args.serviceTime)] * args.numServers

        random.shuffle(serviceRatePerServer)
        # print sum(serviceRatePerServer), (1/float(args.serviceTime)) * args.numServers
        assert sum(serviceRatePerServer) > 0.99 *\
            (1/float(args.serviceTime)) * args.numServers
        assert sum(serviceRatePerServer) <=\
            (1/float(args.serviceTime)) * args.numServers

        # Start the servers
        for i in range(args.numServers):
            st = 1/float(serviceRatePerServer[i])
            serv = server.Server(i,
                                 resourceCapacity=args.serverConcurrency,
                                 serviceTime=st,
                                 serviceTimeModel=args.serviceTimeModel,
                                 probeCostFraction=args.probeCostFraction)
            servers.append(serv)
    elif(args.expScenario == "timeVaryingServiceTimeServers"):
        assert args.intervalParam != 0.0
        assert args.timeVaryingDrift != 0.0

        # Start the servers
        for i in range(args.numServers):
            serv = server.Server(i,
                                 resourceCapacity=args.serverConcurrency,
                                 serviceTime=(args.serviceTime),
                                 serviceTimeModel=args.serviceTimeModel,
                                 probeCostFraction=args.probeCostFraction)
            mup = muUpdater.MuUpdater(serv, args.intervalParam,
                                      args.serviceTime,
                                      args.timeVaryingDrift)
            # Simulation.activate(mup, mup.run(), at=0.0)
            env.env.process(mup.run())
            servers.append(serv)
    else:
        print("Unknown experiment scenario")
        sys.exit(-1)

    baseDemandWeight = 1.0
    clientWeights = []
    assert args.highDemandFraction >= 0 and args.highDemandFraction < 1.0
    assert args.demandSkew >= 0 and args.demandSkew < 1.0
    assert not (args.demandSkew == 0 and args.highDemandFraction != 0)
    assert not (args.demandSkew != 0 and args.highDemandFraction == 0)

    if(args.highDemandFraction > 0.0 and args.demandSkew >= 0):
        heavyClientWeight = baseDemandWeight *\
            args.demandSkew/args.highDemandFraction
        numHeavyClients = int(args.highDemandFraction * args.numClients)
        heavyClientWeights = [heavyClientWeight] * numHeavyClients

        lightClientWeight = baseDemandWeight *\
            (1 - args.demandSkew)/(1 - args.highDemandFraction)
        numLightClients = args.numClients - numHeavyClients
        lightClientWeights = [lightClientWeight] * numLightClients
        clientWeights = heavyClientWeights + lightClientWeights
    else:
        clientWeights = [baseDemandWeight] * args.numClients

    assert sum(clientWeights) > 0.99 * args.numClients
    assert sum(clientWeights) <= args.numClients

    # This is where we set the inter-arrival times based on
    # the required utilization level and the service time
    # of the overall server pool.
    arrivalRate = 0
    interArrivalTime = 0
    if (len(serviceRatePerServer) > 0):
        print(serviceRatePerServer)
        arrivalRate = (args.utilization * sum(serviceRatePerServer))
        interArrivalTime = 1/float(arrivalRate)
    else:
        arrivalRate = args.numServers *\
            (args.utilization * args.serverConcurrency *
             1/float(args.serviceTime))
        interArrivalTime = 1/float(arrivalRate)

    # Start the clients
    print(f"creating {args.numClients} clients of type {args.clientTypes}")
    for i in range(args.numClients):
        # Cycle through client types if there are fewer types than clients
        c = create_client(args.clientTypes,
                          id_="Client%s" % (i),
                          serverList=servers,
                          replicaSelectionStrategy=args.selectionStrategy,
                          accessPattern=args.accessPattern,
                          replicationFactor=args.replicationFactor,
                          backpressure=args.backpressure,
                          shadowReadRatio=args.shadowReadRatio,
                          rateInterval=args.rateInterval,
                          cubicC=args.cubicC,
                          cubicSmax=args.cubicSmax,
                          cubicBeta=args.cubicBeta,
                          hysterisisFactor=args.hysterisisFactor,
                          probeInterval=args.probeInterval,
                          demandWeight=clientWeights[i],
                          concurrency=args.serverConcurrency)
        clients.append(c)

    # Start workload generators (analogous to YCSB)
    latencyMonitor = Monitor(name="Latency")

    for i in range(args.numWorkload):
        w = workload.Workload(i, 
                              latencyMonitor,
                              clients,
                              args.workloadModel,
                              interArrivalTime * args.numWorkload,
                              args.numRequests/args.numWorkload,
                              args.numWorkload)
        # Simulation.activate(w, w.run(),
                            # at=0.0),
        env.env.process(w.run())
        workloadGens.append(w)

    # Begin simulation
    # Simulation.simulate(until=args.simulationDuration)
    start_time = time.time()
    print("utilization", args.utilization, "arrivalRate", arrivalRate, "interArrivalTime", interArrivalTime, "service rate", 1/float(args.serviceTime))
    print(f"Starting simulation with duration: {args.simulationDuration}")
    env.env.run(until=args.simulationDuration)
    end_time = time.time()
    print(f"creating {args.numWorkload} workloads with total interArrivalTime {interArrivalTime} \
        invidiual interArrivalTime {interArrivalTime * args.numWorkload} \
        model {args.workloadModel} model_param {interArrivalTime * args.numWorkload} numreqeust {args.numRequests} \
        probe interval {interArrivalTime / args.numClients}")
    print(f"Simulation completed at env-time:", env.env.now, ", event left:", len(env.env._queue), ", real time passed:", end_time - start_time, "seconds")
    left_requests = []
    for w in workloadGens:
        left_requests.append(w.numRequests)
        # print("workload ", w.id, "left", w.numRequests, "left")
    print("left requests", left_requests)
    #
    # Print a bunch of timeseries
    #
    namingPrefix = args.selectionStrategy + '_' +  str(args.utilization)
    pendingRequestsFD = open("../%s/%s_PendingRequests" %
                             (args.logFolder,
                              namingPrefix), 'w')
    waitMonFD = open("../%s/%s_WaitMon" % (args.logFolder,
                                           namingPrefix), 'w')
    actMonFD = open("../%s/%s_ActMon" % (args.logFolder,
                                         namingPrefix), 'w')
    latencyFD = open("../%s/%s_Latency" % (args.logFolder,
                                           namingPrefix), 'w')
    latencyTrackerFD = open("../%s/%s_LatencyTracker" %
                            (args.logFolder, namingPrefix), 'w')
    rateFD = open("../%s/%s_Rate" % (args.logFolder,
                                     namingPrefix), 'w')
    tokenFD = open("../%s/%s_Tokens" % (args.logFolder,
                                        namingPrefix), 'w')
    receiveRateFD = open("../%s/%s_ReceiveRate" % (args.logFolder,
                                                   namingPrefix), 'w')
    edScoreFD = open("../%s/%s_EdScore" % (args.logFolder,
                                           namingPrefix), 'w')
    serverRRFD = open("../%s/%s_serverRR" % (args.logFolder,
                                             namingPrefix), 'w')
    serverUtilFD = open("../%s/%s_serverUtil" % (args.logFolder,
                                                 namingPrefix), 'w')
    modelFD = open("../%s/%s_Model" % (args.logFolder,
                                       namingPrefix), 'w')
    probeRateFD = open("../%s/%s_ProbeRate" % (args.logFolder,
                                               namingPrefix), 'w')
    for clientNode in clients:
        # client_id timestamp server_id pending_request_count
        printMonitorTimeSeriesToFile(pendingRequestsFD,
                                     clientNode.id,
                                     clientNode.pendingRequestsMonitor)
        # client_id timestamp server_id response_time_record_by_client
        printMonitorTimeSeriesToFile(latencyTrackerFD,
                                     clientNode.id,
                                     clientNode.latencyTrackerMonitor)
        # backpressure related ignore
        printMonitorTimeSeriesToFile(rateFD,
                                     clientNode.id,
                                     clientNode.rateMonitor)
        printMonitorTimeSeriesToFile(tokenFD,
                                     clientNode.id,
                                     clientNode.tokenMonitor)
        printMonitorTimeSeriesToFile(receiveRateFD,
                                     clientNode.id,
                                     clientNode.receiveRateMonitor)
        # client_id timestamp server_id queueSizeAfter serviceTime estimated_queue_length score
        printMonitorTimeSeriesToFile(edScoreFD,
                                     clientNode.id,
                                     clientNode.edScoreMonitor)
        print(clientNode.id, "choose error rate", clientNode.chooseErrorCount / clientNode.totalCount)

        if args.clientTypes == "PALB":
            printMonitorTimeSeriesToFile(modelFD,
                                        clientNode.id,
                                        clientNode.modelMonitor)
            printMonitorTimeSeriesToFile(probeRateFD,
                                        clientNode.id,
                                        clientNode.probeIntervalMonitor)
        if args.clientTypes == 'Prequal':
            printMonitorTimeSeriesToFile(probeRateFD, clientNode.id, clientNode.probeIntervalMonitor)
    for serv in servers:
        print("--------------server", serv.id, "--------------------")
        print(f"waitMon length: {len(serv.waitMon)} actMon length: {len(serv.actMon)}")
        # if len(serv.waitMon) > 0:
        #     print(f"Server {serv.id} first few waitMon entries: {list(serv.waitMon)[:3]}")
        # if len(serv.actMon) > 0:
        #     print(f"Server {serv.id} first few actMon entries: {list(serv.actMon)[:3]}")
        printMonitorTimeSeriesToFile(waitMonFD,
                                     serv.id,
                                     serv.waitMon)  # Changed from serv.queueResource.waitMon
        printMonitorTimeSeriesToFile(actMonFD,
                                     serv.id,
                                     serv.actMon)   # Changed from serv.queueResource.actMon
        printMonitorTimeSeriesToFile(serverRRFD,
                                     serv.id,
                                     serv.serverRRMonitor)

        printMonitorTimeSeriesToFile(serverUtilFD,
                                    serv.id,
                                    serv.utilizationMonitor)
        print( "Waiting Mean:", serv.waitMon.mean(), "Action Mean:", serv.actMon.mean())       # Changed from serv.queueResource.waitMon.mean()

    print( "------- Latency ------")
    if (latencyMonitor.__len__() > 0):
        print( "Mean Latency:",\
          sum([float(entry[1].split()[0]) for entry in latencyMonitor])/float(latencyMonitor.__len__()))

    # printMonitorTimeSeriesToFile(latencyFD, "0",
    #                              latencyMonitor)
    # assert args.numRequests == latencyMonitor.__len__()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Absinthe sim.')
    parser.add_argument('--numClients', nargs='?',
                        type=int, default=1)
    parser.add_argument('--numServers', nargs='?',
                        type=int, default=1)
    parser.add_argument('--numWorkload', nargs='?',
                        type=int, default=1)
    parser.add_argument('--serverConcurrency', nargs='?',
                        type=int, default=1)
    parser.add_argument('--serviceTime', nargs='?',
                        type=float, default=1)
    parser.add_argument('--workloadModel', nargs='?',
                        type=str, default="constant")
    parser.add_argument('--utilization', nargs='?',
                        type=float, default=0.90)
    parser.add_argument('--serviceTimeModel', nargs='?',
                        type=str, default="constant")
    parser.add_argument('--replicationFactor', nargs='?',
                        type=int, default=1)
    parser.add_argument('--selectionStrategy', nargs='?',
                        type=str, default="pending")
    parser.add_argument('--shadowReadRatio', nargs='?',
                        type=float, default=0.10)
    parser.add_argument('--rateInterval', nargs='?',
                        type=int, default=10)
    parser.add_argument('--cubicC', nargs='?',
                        type=float, default=0.000004)
    parser.add_argument('--cubicSmax', nargs='?',
                        type=float, default=10)
    parser.add_argument('--cubicBeta', nargs='?',
                        type=float, default=0.2)
    parser.add_argument('--hysterisisFactor', nargs='?',
                        type=float, default=2)
    parser.add_argument('--backpressure', action='store_true',
                        default=False)
    parser.add_argument('--accessPattern', nargs='?',
                        type=str, default="uniform")
    parser.add_argument('--nwLatencyBase', nargs='?',
                        type=float, default=0.960)
    parser.add_argument('--nwLatencyMu', nargs='?',
                        type=float, default=0.040)
    parser.add_argument('--nwLatencySigma', nargs='?',
                        type=float, default=0.0)
    parser.add_argument('--expPrefix', nargs='?',
                        type=str, default="")
    parser.add_argument('--seed', nargs='?',
                        type=int, default=25072014)
    parser.add_argument('--simulationDuration', nargs='?',
                        type=int, default=500)
    parser.add_argument('--numRequests', nargs='?',
                        type=int, default=100)
    parser.add_argument('--logFolder', nargs='?',
                        type=str, default="logs")
    parser.add_argument('--expScenario', nargs='?',
                        type=str, default="")
    parser.add_argument('--demandSkew', nargs='?',
                        type=float, default=0)
    parser.add_argument('--highDemandFraction', nargs='?',
                        type=float, default=0)
    parser.add_argument('--slowServerFraction', nargs='?',
                        type=float, default=0)
    parser.add_argument('--slowServerSlowness', nargs='?',
                        type=float, default=0)
    parser.add_argument('--intervalParam', nargs='?',
                        type=float, default=0.0)
    parser.add_argument('--timeVaryingDrift', nargs='?',
                        type=float, default=0.0)
    # Add clientTypes argument
    parser.add_argument('--clientTypes', 
                        type=str, default="C3")
    parser.add_argument('--probeCostFraction',
                        type=float, default=0.1)
    parser.add_argument('--probeInterval',
                        type=float, default=0.5)

    args = parser.parse_args()

    runExperiment(args)
