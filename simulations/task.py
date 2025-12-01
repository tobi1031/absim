import env

class Task():
    """A simple Task. Applications may subclass this
       for holding specific attributes if need be"""
    
    def __init__(self, id_, latencyMonitor, isProbe = False):
        self.id = id_
        self.start = env.env.now
        self.completionEvent = env.env.event()
        self.isProbe = isProbe
        # self.completionEvent = Simulation.SimEvent("ClientToServerCompletion")
        self.latencyMonitor = latencyMonitor

    # Used as a notifier mechanism
    def sigTaskComplete(self, piggyBack=None):
        if (self.completionEvent is not None):
            # print("Task.sigTaskComplete id_", self.id, "at time", env.env.now)
            self.completionEvent.succeed(piggyBack)
