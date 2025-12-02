import sys
import pandas as pd
import numpy as np

def main():
    if len(sys.argv) != 3:
        print("Usage: python factorial_results.py <prefix> <dir>")
        sys.exit(1)

    prefix = sys.argv[1]
    dir_name = sys.argv[2]

    # 构建文件路径
    file_path = f"../{dir_name}/{prefix}_Latency"

    # 读取数据，自动推断分隔符（通常是空格或制表符）
    latency = pd.read_csv(file_path, sep=r'\s+', header=None, names=["ServerId", "Timestamp", "Latency"])
    if latency.empty:
        print(f"Error: No data read from {file_path}")
        sys.exit(1)

    # 过滤预热数据
    filtered_latency = latency[latency["Timestamp"] > 2000]["Latency"]
    if filtered_latency.empty:
        print(f"Error: No data after filtering from {file_path}")
        sys.exit(1)

    # 计算分位数
    quantiles = np.quantile(filtered_latency, [0.5, 0.95, 0.99])

    # 打印结果，格式与R的c()函数一致
    result = [prefix] + quantiles.tolist()
    print(' '.join(map(str, result)))

if __name__ == "__main__":
    main()