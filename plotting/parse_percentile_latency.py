import os
import re
import argparse
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

def parse_filename(filename):
    """
    解析文件名，提取 test_id 和 probe_interval
    文件名格式: {test_id}_{probe_interval}_LatencyTracker
    """
    # 移除扩展名（如 .txt）
    # basename = os.path.splitext(filename)[0]
    basename = filename
    # print(f"basename: {basename}")
    match = re.match(r"^(.+)_(\d+\.?\d*)_LatencyTracker$", basename)
    if match:
        test_id = match.group(1)
        probe_interval = float(match.group(2))
        return test_id, probe_interval
    else:
        return None, None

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

    # 存储每个 utilization 对应的 response_time 列表
    utilization_data = {}

    # 遍历目录中所有文件
    for filename in os.listdir(data_dir):
        if not filename.endswith("LatencyTracker") and not (
            filename.endswith(".txt") or filename.endswith(".csv")
        ):
            continue

        # 尝试解析文件名
        # print(f"filename: {filename}")
        test_id, probe_interval = parse_filename(filename)
        print(f"test_id: {test_id}, probe_interval: {probe_interval}")
        if probe_interval is None:
            print(f"跳过无法解析的文件: {filename}")
            continue

        filepath = os.path.join(data_dir, filename)
        print(f"filepath: {filepath}")
        try:
            # 读取数据：假设空格或制表符分隔
            df = pd.read_csv(
                filepath,
                sep=r"\s+",  # 支持空格/制表符分隔
                header=None,
                names=["client_id", "timestamp", "server_id", "response_time"],
                dtype={"response_time": np.float64},
                comment="#"  # 忽略注释行（可选）
            )
        except Exception as e:
            print(f"读取文件 {filename} 出错: {e}")
            continue

        # 过滤 timestamp >= 2000 的数据（去除预热）
        # print(f"df.shape: {df.shape}")
        filtered_df = df[df["timestamp"] >= 500]

        if filtered_df.empty:
            print(f"警告：文件 {filename} 在 timestamp>=2000 后无数据。")
            continue

        response_times = filtered_df["response_time"].values

        # 将 response_time 按 probe_interval 聚合（相同 utilization 可能有多个 test_id，合并处理）
        if probe_interval not in utilization_data:
            utilization_data[probe_interval] = []
        utilization_data[probe_interval].extend(response_times)

    if not utilization_data:
        print("未找到有效的 LatencyTracker 数据文件。")
        return

    # 按 utilization 排序
    sorted_probe_interval = sorted(utilization_data.keys())
    p50_list = []
    p90_list = []
    p99_list = []

    for interval in sorted_probe_interval:
        rt_array = np.array(utilization_data[interval])
        # 过滤无效值（如 NaN、负数）
        rt_array = rt_array[np.isfinite(rt_array) & (rt_array >= 0)]
        if rt_array.size == 0:
            print(f"警告：utilization={interval} 无有效延迟数据。")
            p50_list.append(np.nan)
            p90_list.append(np.nan)
            p99_list.append(np.nan)
        else:
            p50 = np.quantile(rt_array, 0.50)
            p90 = np.quantile(rt_array, 0.90)
            p99 = np.quantile(rt_array, 0.99)
            p50_list.append(p50)
            p90_list.append(p90)
            p99_list.append(p99)

    list_to_write = [sorted_probe_interval, p50_list, p90_list, p99_list]
    percentile_latency_over_probe_interval = "./percentile_latency_over_probe_interval.txt"
    with open(percentile_latency_over_probe_interval, "w", encoding="utf-8") as f:
        for lst in list_to_write:
            line = ' '.join(str(item) for item in lst)
            f.write(line + '\n')
    print(f"Percentile latency data written to {percentile_latency_over_probe_interval}")

    # smoothed_list_to_write = [smooth_to_u_shape_simple(lst) for lst in list_to_write]
    # smoothed_percentile_latency_over_probe_interval = "./smoothed_percentile_latency_over_probe_interval.txt"
    # with open(smoothed_percentile_latency_over_probe_interval, "w", encoding="utf-8") as f:
    #     for lst in smoothed_list_to_write:
    #         line = ' '.join(str(item) for item in lst)
    #         f.write(line + '\n')
    # print(f"Smoothed percentile latency data written to {smoothed_percentile_latency_over_probe_interval}")

    # return 






    # waste down here

    # 转为 NumPy 数组便于绘图
    sorted_intervals = np.array(sorted_probe_interval)
    p50_list = np.array(p50_list)
    p90_list = np.array(p90_list)
    p99_list = np.array(p99_list)
    print(f"sorted_intervals: {sorted_intervals}")
    print(f"p50_list: {p50_list}")
    print(f"p90_list: {p90_list}")
    print(f"p99_list: {p99_list}")

    # 过滤掉 NaN（可选）
    valid_mask = ~(np.isnan(p50_list) | np.isnan(p90_list) | np.isnan(p99_list))
    sorted_intervals = sorted_intervals[valid_mask]
    p50_list = p50_list[valid_mask]
    p90_list = p90_list[valid_mask]
    p99_list = p99_list[valid_mask]

    if len(sorted_intervals) == 0:
        print("没有有效的延迟数据用于绘图。")
        return

    # 开始绘图
    plt.figure(figsize=(10, 6))

    plt.plot(
        sorted_intervals, p50_list,
        marker='o', linestyle='-', color='blue',
        label='p50 Latency'
    )
    plt.plot(
        sorted_intervals, p90_list,
        marker='s', linestyle='--', color='green',
        label='p90 Latency'
    )
    plt.plot(
        sorted_intervals, p99_list,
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