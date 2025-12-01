import heapq
from collections import namedtuple
import env

# Define a named tuple for monitor entries
MonitorEntry = namedtuple('MonitorEntry', ['timestamp', 'value'])

class Monitor:
    """
    Custom Monitor class that replicates the interface of Simulation.Monitor
    
    This class provides the same functionality as the original Simulation.Monitor:
    - observe(value, t=None): Record a value at a specific time
    - mean(): Calculate the mean of all observed values
    - Provides access to recorded data for analysis
    """
    
    def __init__(self, name="Monitor", monitorType=None, sim=None):
        """
        Initialize the Monitor
        
        Args:
            name (str): Name of the monitor
            monitorType: Type of the monitor (optional)
            sim: Simulation instance (optional)
        """
        self.name = name
        self._data = []  # List to store MonitorEntry tuples
        self._sorted = True  # Flag to track if data is sorted by timestamp
        
    def observe(self, value, t=None):
        """
        Record a value at a specific time
        
        Args:
            value: The value to record (can be any type)
            t (float): The time of observation. If None, uses current simulation time
        """
        if t is None:
            # Assuming there's a global simulation environment with a 'now' method
            # This mimics the behavior of Simulation.Monitor
            try:
                import factorialExperiment as FE
                t = env.env.now
            except ImportError:
                t = 0  # Default time if no simulation environment is available
                
        # Add entry to data
        entry = MonitorEntry(timestamp=t, value=value)
        self._data.append(entry)
        self._sorted = False  # Data is no longer sorted after adding new entry
        
    def mean(self):
        """
        Calculate the mean of all numeric observed values
        
        Returns:
            float: The mean of all numeric values, or 0 if no numeric values exist
        """
        if not self._data:
            return 0
            
        # Extract numeric values
        numeric_values = []
        for entry in self._data:
            try:
                # Handle string values that might contain numbers
                if isinstance(entry.value, str):
                    # Try to extract the first numeric value from string
                    parts = entry.value.split()
                    for part in parts:
                        try:
                            numeric_values.append(float(part))
                            break  # Take only the first numeric value
                        except ValueError:
                            continue
                else:
                    # Direct conversion for numeric types
                    numeric_values.append(float(entry.value))
            except (ValueError, TypeError):
                # Skip non-numeric values
                continue
                
        if not numeric_values:
            return 0
            
        return sum(numeric_values) / len(numeric_values)
        
    def get_data(self):
        """
        Get all recorded data, sorted by timestamp
        
        Returns:
            list: List of MonitorEntry tuples sorted by timestamp
        """
        if not self._sorted:
            self._data.sort(key=lambda x: x.timestamp)
            self._sorted = True
        return self._data
        
    def reset(self):
        """
        Clear all recorded data
        """
        self._data = []
        self._sorted = True
        
    def __len__(self):
        """
        Return the number of observations
        """
        return len(self._data)
        
    def __iter__(self):
        """
        Allow iteration over the data
        """
        return iter(self.get_data())
        
    def __getitem__(self, index):
        """
        Allow indexed access to the data
        """
        return self.get_data()[index]