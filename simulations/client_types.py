"""
Module for defining different types of clients with varying behaviors.
"""

from C3client import C3Client
from POD2client import ProbingP2CClient
from L2client import L2Client
from PrequalClient import PrequalClient
from PALBClient import PALBClient
import env

# Client factory function
def create_client(client_type, id_, serverList, replicaSelectionStrategy,
                  accessPattern, replicationFactor, backpressure,
                  shadowReadRatio, rateInterval,
                  cubicC, cubicSmax, cubicBeta, hysterisisFactor, probeInterval,
                  demandWeight, concurrency):
    """
    Factory function to create clients of different types.
    
    Args:
        client_type (str): Type of client to create
        Other args: Standard client constructor arguments
    
    Returns:
        Client: Instance of the specified client type
    """
    client_classes = {
        "C3": C3Client,
        "Pod2": ProbingP2CClient,

        # "high_demand": HighDemandClient,
        # "conservative": ConservativeClient,
        # "bursty": BurstyClient
    }
    # client_class = client_classes.get(client_type, C3Client)
    if client_type == "C3":
        return C3Client(id_, serverList, replicaSelectionStrategy,
                        accessPattern, replicationFactor, backpressure,
                        shadowReadRatio, rateInterval,
                        cubicC, cubicSmax, cubicBeta, hysterisisFactor,
                        demandWeight)
    elif client_type == "Pod2":
        return ProbingP2CClient(id_, serverList, demandWeight)
    elif client_type == "L2":
        return L2Client(id_, serverList, demandWeight)
    elif client_type == "Prequal":
        return PrequalClient(id_=id_, servers=serverList, probe_interval=probeInterval, demandWeight=demandWeight)
    elif client_type == "PALB":
        return PALBClient(id_=id_, servers=serverList, demandWeight=demandWeight, 
                        concurrency=concurrency, accessPattern=accessPattern, replicationFactor=replicationFactor)
    else:
        raise ValueError(f"Unknown client type: {client_type}")
