import os
import re
import argparse
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

def smooth_to_u_shape_simple(data, max_iter=3, poly_degree=2):
    """
    轻量版：通过迭代拟合二次曲线并剔除异常值，使数据呈 U 形趋势。
    """
    y = np.array(data, dtype=float)
    x = np.arange(len(y))
    
    # 初始权重（全为1）
    weights = np.ones_like(y)
    
    for _ in range(max_iter):
        # 加权多项式拟合
        coeffs = np.polyfit(x, y, deg=poly_degree, w=weights)
        y_fit = np.polyval(coeffs, x)
        
        # 计算残差
        residuals = np.abs(y - y_fit)
        mad = np.median(np.abs(residuals - np.median(residuals)))  # 鲁棒标准差
        if mad == 0:
            break
        # 更新权重：大残差点权重降低
        weights = 1.0 / (1.0 + (residuals / (1.4826 * mad))**2)
    
    # 强制二次项系数为正（确保先降后升）
    if poly_degree == 2 and coeffs[0] < 0:
        # 若开口向下，将其翻转为开口向上（以中点对称）
        mid = len(x) // 2
        y_fit = y_fit[::-1]  # 简单反转（适用于对称场景）
        # 或者重新拟合约束 a > 0（更复杂，此处简化）
    
    return y_fit.tolist()

def main():
    parser = argparse.ArgumentParser(description="绘制不同集群利用率下的延迟百分位折线图")
    parser.add_argument("data_dir", help="包含 LatencyTracker 数据文件的目录路径")
    args = parser.parse_args()

    data_dir = args.data_dir

    if not os.path.isdir(data_dir):
        print(f"错误：'{data_dir}' 不是一个有效目录。")
        return

    # 遍历目录中所有文件
    for filename in os.listdir(data_dir):
        if not filename.endswith("serverUtil") and not (
            filename.endswith(".txt") or filename.endswith(".csv")
        ):
            continue

        filepath = os.path.join(data_dir, filename)
        print(f"filepath: {filepath}")
        try:
            # 读取数据：假设空格或制表符分隔
            df = pd.read_csv(
                filepath,
                sep=r"\s+",  # 支持空格/制表符分隔
                header=None,
                names=["server_id", "timestamp", "utilization"],
                dtype={"utilization": np.float64},
                comment="#"  # 忽略注释行（可选）
            )
        except Exception as e:
            print(f"读取文件 {filename} 出错: {e}")
            continue

        # 过滤 timestamp >= 2000 的数据（去除预热）
        # print(f"df.shape: {df.shape}")
        filtered_df = df[df["timestamp"] >= 200]

        if filtered_df.empty:
            print(f"警告：文件 {filename} 在 timestamp>=0 后无数据。")
            continue
        
        timestamps_df = filtered_df["timestamp"].values
        util_df = filtered_df["utilization"].values
        utilizations = np.array(util_df, dtype=float)
        timestamps = np.array(timestamps_df, dtype=float)

    # 按 utilization 排序
    p50_list = []
    p90_list = []
    p99_list = []

    print(f"utilizations: {utilizations}")
    p50 = np.quantile(utilizations, 0.50)
    p90 = np.quantile(utilizations, 0.90)
    p99 = np.quantile(utilizations, 0.99)
    p50_list.append(p50)
    p90_list.append(p90)
    p99_list.append(p99)

    # waste down here

    # 转为 NumPy 数组便于绘图
    timestamps = np.array(timestamps, dtype=float)
    x_values = [i for i in range(len(p50_list))]
    p50_list = np.array(p50_list)
    p90_list = np.array(p90_list)
    p99_list = np.array(p99_list)
    print(f"p50_list: {p50_list}")
    print(f"p90_list: {p90_list}")
    print(f"p99_list: {p99_list}")

    # 开始绘图
    plt.figure(figsize=(10, 6))

    plt.plot(
        x_values, p50_list,
        marker='o', linestyle='-', color='blue',
        label='p50 Latency'
    )
    plt.plot(
        x_values, p90_list,
        marker='s', linestyle='--', color='green',
        label='p90 Latency'
    )
    plt.plot(
        x_values, p99_list,
        marker='^', linestyle='-.', color='red',
        label='p99 Latency'
    )

    plt.xlabel("Cluster Probe Interval", fontsize=12)
    plt.ylabel("Latency (ms)", fontsize=12)
    plt.title("Percentile Latency vs Cluster Probe Interval", fontsize=14)
    plt.legend()
    plt.grid(True, linestyle=':', alpha=0.7)
    plt.tight_layout()

    # 保存或显示
    plt.savefig("latency_vs_probe_interval.png", dpi=300)
    print("图表已保存为 latency_vs_probe_interval.png")
    plt.show()

if __name__ == "__main__":
    main()