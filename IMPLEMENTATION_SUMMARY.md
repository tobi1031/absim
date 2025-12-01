# Custom Monitor Implementation Summary

## Problem
The codebase was trying to access `waitMon` and `actMon` attributes on SimPy Resource objects, but these attributes don't exist in the newer SimPy version. These attributes existed in the older SimPy.Simulation package.

## Solution
We implemented custom monitor structures to replace the missing `waitMon` and `actMon` attributes.

## Changes Made

### 1. Modified `server.py`

Added custom monitors to the Server class:
```python
class Server():
    def __init__(self, id_, resourceCapacity, serviceTime, serviceTimeModel):
        self.queueResource = Resource(env=FE.env, capacity=resourceCapacity)
        # Custom monitors to replace waitMon and actMon
        self.waitMon = Monitor(name="WaitMon")
        self.actMon = Monitor(name="ActMon")

class Executor(Process):
    def run(self):
        start = FE.env.now
        queueSizeBefore = len(self.server.queueResource.queue)
        with self.server.queueResource.request() as req:
            yield req # wait for access
            waitTime = FE.env.now - start         # W_i
            # Record wait time in our custom waitMon
            self.server.waitMon.observe(waitTime, FE.env.now)
            serviceTime = self.server.getServiceTime()  # Mu_i
            # Record service time in our custom actMon
            self.server.actMon.observe(serviceTime, FE.env.now)
            yield FE.env.timeout(serviceTime)
```

### 2. Modified `factorialExperiment.py`

Updated references to use our custom monitors:
```python
# Changed from serv.queueResource.waitMon to serv.waitMon
printMonitorTimeSeriesToFile(waitMonFD, serv.id, serv.waitMon)
# Changed from serv.queueResource.actMon to serv.actMon
printMonitorTimeSeriesToFile(actMonFD, serv.id, serv.actMon)

# Changed from serv.queueResource.waitMon.mean() to serv.waitMon.mean()
print("Mean:", serv.waitMon.mean())
# Changed from serv.queueResource.actMon.mean() to serv.actMon.mean()
print("Mean:", serv.actMon.mean())
```

## Functionality

1. **waitMon**: Tracks waiting times (time requests spend in the queue)
2. **actMon**: Tracks active/processing times (time requests spend being processed)
3. Both monitors use the existing [Monitor](file:///home/uburst/lbq/LB/absim/simulations/monitor.py#L7-L123) class which provides:
   - [observe()](file:///home/uburst/lbq/LB/absim/simulations/monitor.py#L30-L51) method to record values with timestamps
   - [mean()](file:///home/uburst/lbq/LB/absim/simulations/monitor.py#L52-L86) method to calculate average values
   - Iterator interface for accessing recorded data

## Benefits

1. **Compatibility**: Maintains the same interface as the original code
2. **Functionality**: Preserves all monitoring capabilities
3. **Extensibility**: Uses the existing custom [Monitor](file:///home/uburst/lbq/LB/absim/simulations/monitor.py#L7-L123) class which can be enhanced if needed
4. **Consistency**: Follows the same pattern as other monitors in the codebase