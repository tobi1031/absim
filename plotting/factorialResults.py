import sys
import pandas as pd
import numpy as np

def main():
    if len(sys.argv) != 3:
        print("Usage: python3 factorial_results.py <prefix> <dir>")
        sys.exit(1)

    prefix = sys.argv[1]
    dir_name = sys.argv[2]

    # 构建文件路径
    file_path = f"../{dir_name}/{prefix}_LatencyTracker"

    # 读取数据，自动推断分隔符（通常是空格或制表符）
    latency = pd.read_csv(file_path, sep=r'\s+', header=None, names=["ClientId", "Timestamp", "ServerId", "Latency"])
    if latency.empty:
        print(f"Error: No data read from {file_path}")
        sys.exit(1)

    client0_latency = latency[latency["ClientId"] == "PrequalClient0"]
    # print(client0_latency.to_string(index=False))

    # 过滤预热数据
    # 发现居然没有timestemp大于200的数据！
    print("got", len(latency), "data items in total")
    filtered_latency = latency[latency["Timestamp"] > 2000]["Latency"]
    if filtered_latency.empty:
        print(f"Error: No data after filtering from {file_path}")
        sys.exit(1)

    # 计算分位数
    print("got", len(filtered_latency), "data items after filtered")
    quantiles = np.quantile(filtered_latency, [0.5, 0.95, 0.99])

    # 打印结果，格式与R的c()函数一致
    result = [prefix] + quantiles.tolist()
    print(' '.join(map(str, result)))

if __name__ == "__main__":
    main()