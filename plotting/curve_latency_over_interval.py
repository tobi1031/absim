import numpy as np
import matplotlib.pyplot as plt
from scipy.interpolate import make_interp_spline
import argparse

def load_data(filepath):
    """加载数据集"""
    with open(filepath, 'r') as file:
        lines = file.readlines()
    
    x = np.array(list(map(float, lines[0].strip().split())))
    y_list = [np.array(list(map(float, line.strip().split()))) for line in lines[1:]]
    
    return x, y_list

def smooth_curve(x, y, num_points=300):
    """平滑处理曲线"""
    x_new = np.linspace(x.min(), x.max(), num_points)
    spline = make_interp_spline(x, y, k=3)  # BSpline object
    y_smooth = spline(x_new)
    return x_new, y_smooth

def plot_curves(x, y_list, labels=None):
    """绘制并保存曲线图"""
    plt.figure(figsize=(8, 6))
    labels = ["p50", "p90", "p99"]
    
    for i, y in enumerate(y_list):
        label = f'Curve {i+1}' if labels is None else labels[i]
        x_smooth, y_smooth = smooth_curve(x, y)
        plt.plot(x_smooth, y_smooth, label=label, linewidth=1.5)
    
    plt.xlabel('probe interval', fontsize=12)
    plt.ylabel('percentile latency', fontsize=12)
    plt.title('Percentile Latency Over Probe Interval', fontsize=14)
    plt.legend()
    plt.grid(True, which='both', linestyle='--', linewidth=0.5)
    
    plt.tight_layout()
    plt.savefig("percentile_latency_over_probe_interval.pdf", format='pdf', dpi=600, bbox_inches='tight')
    plt.show()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Plot multiple curves from dataset.")
    parser.add_argument("filepath", type=str, help="Path to the dataset file")
    args = parser.parse_args()
    
    x, y_list = load_data(args.filepath)
    plot_curves(x, y_list)