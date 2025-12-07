import itertools
import subprocess
import os
import time
import sys

# uniqId = sys.argv[1]

# simulation duration and numrequest
requestPerClientOnAverage = 150
numClients = [100]
numServers = [40]
numWorkload = [200]
simulationDuration = [ 10 * requestPerClientOnAverage * numClients[0]]
seed = [int(time.time())]
numRequests = [requestPerClientOnAverage * numClients[0]]
# clientTypes = ["C3"]
# clientTypes = ["Pod2"]
# clientTypes = ["L2"]
# clientTypes = ["Prequal"]
clientTypes = ["PALB"]
logFolder = clientTypes[0]
utilization = [0.1, 0.45, 0.7, 1.0]
# utilization = [1.0]
workloadModel = ["poisson"] # 生成task的速率，支持泊松分布和常量分布。分布的具体参数要参考utilization

# server configuration
serverConcurrency = [4] # 实际上就是resource capacity，可以模拟并发线程数
serviceTime = [4] # service time表示server model的参数。例如在指数分布中，service time表示指数分布的lambda
serviceTimeModel = ["random.expovariate"]
probeCostFraction = [0.05]
# probe Interval only works in Prequal
probeInterval = [10]
# probeInterval = [1.0, 2.0, 3.0, 5.0, 8.0, 10.0, 12.0, 15.0, 17.0, 20.0, 22.0]
# probeInterval = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0,
#                      11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0, 18.0, 19.0, 20.0,
#                       25.0, 30.0, 40.0, 50]
# probeInterval = [2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0, 15.0, 20.0, 25.0, 30.0, 40.0, 50.0, 60.0]
replicationFactor = [3] # 这个已经没有用了，已经在代码中设置为len(serverList)
    # expScenario是server的异构设置
    # base：所有server的service time都相同
    # multipleServiceTimeServers：所有server的service time都不同，从低到高排列
    # heterogenousStaticServiceTimeScenario：分成两类，slow server和fast server。但是最终最终分布不变
    # timeVaryingServiceTimeServers：每个server的service time在经过intervalParam之后会改变
    # 50%的概率不变，50%的概率service time乘上 1 / （1 + timeVaryingDrift）===
    # 例如intervalParam = 10，timeVaryingDrift = 5，那么每个server的service time在第10个时间间隔之后会有50%的改变变为原来的1/6
expScenario = ["timeVaryingServiceTimeServers"]
slowServerFraction = [0]
slowServerSlowness = [0]
# slowServerFraction = [0.3, 0.5, 0.7]
# slowServerSlowness = [0.8, 0.5, 0.3]
# timeVaryingDrift = [0]
# intervalParam = [10, 50, 100, 200, 300, 500]
intervalParam = [100]
timeVaryingDrift = [3]
# service rate 乘上(1+timeVaryingDrift)，因此service time除以(1+timeVaryingDrift)
# 所以当timeVaryDrift为3，则service time其实是变短了

# client configuration
demandSkew = [0.0] # heavy client的总流量占比
highDemandFraction = [0.0] # heavy client的数量占比

# network configuration
# network latency 感觉需要小心设置为不大于零的参数
nwLatencyBase = [0.25]
nwLatencyMu = [0.25]
nwLatencySigma = [0.083]

# baseLine configuration
# selectionStrategy = 
# ["expDelay", "random", "pending", "response_time"
#  "weighted_response_time", "primary", "pendingXserviceTime",
#  "clairvoyant", "expdelay", "ds"]
# 实际上是C3以及其他所有对照组
selectionStrategy = ["random"] 

# C3 related parameters
rateInterval = [20]
cubicC = [0.000004]
cubicSmax = [10]
cubicBeta = [0.2]
hysterisisFactor = [2]
shadowReadRatio = [0.1]
# 在原先的设置中，启动了m个server，但是每次都只用其中replicaFactor指定的数量作为replica。并且可能每个task选择的replicaSet都不同
# access pattern设置的就是如何选择这个replicaSet
# 感觉很奇怪，决定放弃这个选项
# 并且replicaSet就等于整个serverSet
accessPattern = ["uniform"]

if not os.path.exists(logFolder):
        os.makedirs(logFolder)

LIST = [numClients,
        numServers,
        numWorkload,
        workloadModel,
        serverConcurrency,
        serviceTime,
        utilization,
        serviceTimeModel,
        replicationFactor,
        selectionStrategy,
        rateInterval,
        cubicC,
        cubicSmax,
        cubicBeta,
        hysterisisFactor,
        shadowReadRatio,
        accessPattern,
        nwLatencyBase,
        nwLatencyMu,
        nwLatencySigma,
        simulationDuration,
        seed,
        numRequests,
        expScenario,
        demandSkew,
        highDemandFraction,
        slowServerFraction,
        slowServerSlowness,
        intervalParam,
        timeVaryingDrift,
        clientTypes,  # Add clientTypes to the list
        probeCostFraction,
        probeInterval,
        ]
PARAM_COMBINATIONS = list(itertools.product(*LIST))

print(len(PARAM_COMBINATIONS))

basePath = os.getcwd()

for combination in PARAM_COMBINATIONS:
        numClients, numServers, numWorkload, \
            workloadModel, serverConcurrency, \
            serviceTime, utilization, \
            serviceTimeModel, replicationFactor, selectionStrategy, \
            rateInterval, cubicC, cubicSmax, \
            cubicBeta, hysterisisFactor, shadowReadRatio, \
            accessPattern, nwLatencyBase, \
            nwLatencyMu, nwLatencySigma, \
            simulationDuration, seed, \
            numRequests, expScenario, \
            demandSkew, highDemandFraction, \
            slowServerFraction, \
            slowServerSlowness, intervalParam, \
            timeVaryingDrift, clientTypes, probeCostFraction, probeInterval = combination  # Add clientTypes

        os.chdir(basePath + "/simulations") # 改变工作目录到指定路径
        backpressure = ""

        if (selectionStrategy == "expDelay"):
            # backpressure = "--backpressure"
            backpressure = ""


        cmd = ("python3 factorialExperiment.py "
               "--numClients %s "
               "--numServers %s "
               "--numWorkload %s "
               "--workloadModel %s "
               "--serverConcurrency %s "
               "--serviceTime %s "
               "--utilization %s "
               "--serviceTimeModel %s "
               "--replicationFactor %s "
               "--selectionStrategy %s "
               "--shadowReadRatio %s "
               "--rateInterval %s "
               "--cubicC %s "
               "--cubicSmax %s "
               "--cubicBeta %s "
               "--hysterisisFactor %s "
               "--accessPattern %s "
               "--nwLatencyBase %s "
               "--nwLatencyMu %s "
               "--nwLatencySigma %s "
               "--expPrefix %s "
               "--simulationDuration %s "
               "--seed %s "
               "--numRequests %s "
               "--expScenario %s "
               "--demandSkew %s "
               "--highDemandFraction %s "
               "--slowServerFraction %s "
               "--slowServerSlowness %s "
               "--intervalParam %s "
               "--timeVaryingDrift %s "
               "--clientTypes %s "
               "--probeCostFraction %s "
               "--probeInterval %s "
               "--logFolder %s %s") % (
                   numClients,
                   numServers,
                   numWorkload,
                   workloadModel,
                   serverConcurrency,
                   serviceTime,
                   utilization,
                   serviceTimeModel,
                   replicationFactor,
                   selectionStrategy,
                   shadowReadRatio,
                   rateInterval,
                   cubicC,
                   cubicSmax,
                   cubicBeta,
                   hysterisisFactor,
                   accessPattern,
                   nwLatencyBase,
                   nwLatencyMu,
                   nwLatencySigma,
                   selectionStrategy,
                   simulationDuration,
                   seed,
                   numRequests,
                   expScenario,
                   demandSkew,
                   highDemandFraction,
                   slowServerFraction,
                   slowServerSlowness,
                   intervalParam,
                   timeVaryingDrift,
                   clientTypes,
                   probeCostFraction,
                   probeInterval,
                   logFolder,
                   backpressure)
        print(cmd)
        proc = subprocess.Popen(cmd.split(),
                                stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        out, err = proc.communicate()
        print(out.decode('utf-8'))
        print(err.decode('utf-8'))  # Decode bytes to string
        
        if (proc.returncode != 0):
            print(' '.join(map(lambda x: str(x), combination)) + " ERROR")
        else:
            # print("start drawing...")
            os.chdir(basePath + "/plotting")
            # # cmd = "python3 factorialResults.py %s %s"\
            # #     % (selectionStrategy, logFolder)
            # cmd = "python3 timeseries.py %s %s"\
            #     % (logFolder, selectionStrategy)
            # proc = subprocess.Popen(cmd.split(),
            #                         stdin=subprocess.PIPE,
            #                         stdout=subprocess.PIPE,
            #                         stderr=subprocess.PIPE)
            # out, err = proc.communicate()
            # if (proc.returncode != 0):
            #     print(out.decode('utf-8'))  # Decode bytes to string
            #     print(err.decode('utf-8'))  # Decode bytes to string
            # else:
            #     print(out.decode('utf-8'))
            #     for line in out.decode('utf-8').split("\n"):  # Decode bytes to string
            #         if (selectionStrategy in line):
            #             parts = line.split()
            #             for i in range(len(parts)):
            #                 parts[i] = parts[i][1:-1]
            #             print(' '.join(map(lambda x: str(x), combination))\
            #                 + " " + ' '.join(parts))
            #             sys.stdout.flush()
            # print("drawing done.")


        os.chdir(basePath)
