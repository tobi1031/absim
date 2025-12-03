import numpy as np
from scipy import stats

class NormalDistributionTracker:
    """
    A module that maintains a normal distribution based on incoming data points
    and provides percentile value querying capabilities.
    """
    
    def __init__(self):
        """Initialize the tracker with empty data."""
        self.data_points = []
        self.mean = 0.0
        self.std_dev = 1.0
        self.distribution = None
        
    def add_data_point(self, value):
        """
        Add a new data point and update the distribution parameters.
        
        Args:
            value (float): The new data point to add
        """
        self.data_points.append(value)
        # Update distribution parameters
        self.mean = np.mean(self.data_points)
        self.std_dev = np.std(self.data_points) if len(self.data_points) > 1 else 1.0
        
        # Create/update the normal distribution
        if self.std_dev > 0:
            self.distribution = stats.norm(self.mean, self.std_dev)
        else:
            # Handle case where all values are the same
            self.distribution = stats.norm(self.mean, 1e-10)
            
    def get_percentile(self, percentile):
        """
        Get the value at the specified percentile.
        
        Args:
            percentile (float): Percentile value between 0 and 100
            
        Returns:
            float: The value at the specified percentile
        """
        if not self.distribution:
            return 0.0
            
        if percentile < 0 or percentile > 100:
            raise ValueError("Percentile must be between 0 and 100")
            
        return self.distribution.ppf(percentile)
        
    def get_probability_density(self, value):
        """
        Get the probability density at a specific value.
        
        Args:
            value (float): The value to evaluate
            
        Returns:
            float: Probability density at the given value
        """
        if not self.distribution:
            return 0.0
            
        return self.distribution.pdf(value)
        
    def get_z_score(self, value):
        """
        Get the Z-score for a value (standard deviations from mean).
        
        Args:
            value (float): The value to calculate Z-score for
            
        Returns:
            float: Z-score of the value
        """
        if self.std_dev == 0:
            return 0.0
        return (value - self.mean) / self.std_dev
        
    def get_statistics(self):
        """
        Get current distribution statistics.
        
        Returns:
            dict: Dictionary containing mean, std_dev, and data count
        """
        return {
            'mean': self.mean,
            'std_dev': self.std_dev,
            'count': len(self.data_points)
        }
        
    def reset(self):
        """Reset the tracker to initial state."""
        self.data_points = []
        self.mean = 0.0
        self.std_dev = 1.0
        self.distribution = None