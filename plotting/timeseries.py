import sys
import os
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns

# 设置中文字体和样式（可选）
plt.rcParams['font.sans-serif'] = ['SimHei']  # 用来正常显示中文标签
plt.rcParams['axes.unicode_minus'] = False    # 用来正常显示负号
sns.set_style("whitegrid")

def load_and_filter(file_path, names, filter_col=None, filter_val=2000):
    """通用的数据加载和过滤函数"""
    if not os.path.exists(file_path):
        print(f"Warning: {file_path} does not exist.")
        return pd.DataFrame(columns=names)
    
    df = pd.read_csv(file_path, sep=r'\s+', header=None, names=names)
    if filter_col is not None:
        df = df[df[filter_col] > filter_val]
    return df

def plot_facet_line(df, x, y, row, title, filename, figsize=(15, 8), ylim=None):
    # print("df", df)
    # print("x", x)
    # print("y", y)
    # print("row", row)
    # print("title", title)
    # print("filename", filename)
    """绘制分面折线图"""
    # Check if dataframe is empty or has no unique rows for the facet
    if df.empty or df[row].nunique() == 0:
        print(f"Warning: No data to plot for {title}")
        return
        
    g = sns.FacetGrid(df, row=row, sharex=True, sharey=False, height=3, aspect=5)
    g.map(plt.plot, x, y, linewidth=2)
    g.set_titles(row_template="%s: {row_name}" % row)
    g.set_axis_labels('Timestamp', y)
    if ylim:
        g.set(ylim=ylim)
    plt.suptitle(title, y=1.02)
    plt.tight_layout()
    g.savefig(filename, bbox_inches='tight')
    plt.close()

def plot_facet_scatter(df, x, y, row, title, filename, figsize=(15, 8), ylim=None, hue=None):
    """绘制分面散点图"""
    # Check if dataframe is empty or has no unique rows for the facet
    if df.empty or df[row].nunique() == 0:
        print(f"Warning: No data to plot for {title}")
        return
        
    g = sns.FacetGrid(df, row=row, hue=hue, sharex=True, sharey=False, height=3, aspect=5)
    g.map(plt.scatter, x, y, s=16) # size=4 in R roughly maps to s=16 in matplotlib
    g.set_titles(row_template="%s: {row_name}" % row)
    g.set_axis_labels('Timestamp', y)
    if ylim:
        g.set(ylim=ylim)
    if hue:
        g.add_legend()
    plt.suptitle(title, y=1.02)
    plt.tight_layout()
    g.savefig(filename, bbox_inches='tight')
    plt.close()

def plot_histogram(df, x, row, title, filename, binwidth=20, figsize=(15, 30)):
    """绘制分面直方图"""
    # Check if dataframe is empty or has no unique rows for the facet
    if df.empty or df[row].nunique() == 0:
        print(f"Warning: No data to plot for {title}")
        return
        
    g = sns.FacetGrid(df, row=row, sharex=False, sharey=False, height=3, aspect=5)
    g.map(plt.hist, x, bins=np.arange(df[x].min(), df[x].max() + binwidth, binwidth))
    g.set_titles(row_template="%s: {row_name}" % row)
    g.set_axis_labels(x, 'Count')
    plt.suptitle(title, y=1.02)
    plt.tight_layout()
    g.savefig(filename, bbox_inches='tight', dpi=150)
    plt.close()

def main():
    if len(sys.argv) != 3:
        print("Usage: python timeseries.py <log_dir> <prefix>")
        sys.exit(1)

    prefix = sys.argv[2]
    log_dir = "../" + sys.argv[1]

    # --- 1. 处理 Latency 文件 ---
    print(f"processing {prefix}_Latency")
    latency_file = os.path.join(log_dir, f"{prefix}_Latency")
    latency = load_and_filter(latency_file, ["ServerId", "Timestamp", "Latency", "ClientId"], "Timestamp")
    if latency.empty:
        print(f"Error: No data read from {latency_file}")
    else:
        # 打印摘要
        print(latency.describe())

        # 按 ClientId 计算分位数
        def q50(x): return np.quantile(x, 0.5)
        def q95(x): return np.quantile(x, 0.95)
        def q99(x): return np.quantile(x, 0.99)

        lat50_by_client = latency.groupby('ClientId')['Latency'].apply(q50)
        lat95_by_client = latency.groupby('ClientId')['Latency'].apply(q95)
        lat99_by_client = latency.groupby('ClientId')['Latency'].apply(q99)

        range50 = lat50_by_client.max() - lat50_by_client.min()
        range95 = lat95_by_client.max() - lat95_by_client.min()
        range99 = lat99_by_client.max() - lat99_by_client.min()

        global_quantiles = np.quantile(latency['Latency'], [0.5, 0.95, 0.99, 0.999])
        result = [prefix] + global_quantiles.tolist() + [range50, range95, range99]
        print(' '.join(map(str, result)))

    # --- 2. 处理其他监控文件 ---
    act_mon = load_and_filter(os.path.join(log_dir, f"{prefix}_ActMon"), ["ServerId", "Timestamp", "ActiveRequests"])
    wait_mon = load_and_filter(os.path.join(log_dir, f"{prefix}_WaitMon"), ["ServerId", "Timestamp", "WaitingRequests"])
    pending_requests = load_and_filter(os.path.join(log_dir, f"{prefix}_PendingRequests"), ["ClientId", "Timestamp", "ServerId", "PendingRequests"])
    latency_samples = load_and_filter(os.path.join(log_dir, f"{prefix}_LatencyTracker"), ["ClientId", "Timestamp", "ServerId", "LatencySample"])
    server_rr = load_and_filter(os.path.join(log_dir, f"{prefix}_serverRR"), ["ServerId", "Timestamp", "Tick"])

    # --- 3. 生成图表 ---
    # Latency for Client1
    print(f"processing {latency_file}")
    if not latency.empty:
        client1_latency = latency[latency['ClientId'] == 'Client1']
        plot_facet_scatter(client1_latency, 'Timestamp', 'Latency', 'ServerId', f'{prefix} Latency', os.path.join(log_dir, f'{prefix}_latency.pdf'), ylim=(0, 200))
    else:
        print(f"Error: No data read from {latency_file}")

    # Active Requests
    print(f"processing {act_mon_file}")
    if not act_mon.empty:
        print(act_mon)
        plot_facet_line(act_mon, 'Timestamp', 'ActiveRequests', 'ServerId', f'{prefix} Act', f'{log_dir}_{prefix}_act.mon.pdf')
    else:
        print(f"Error: No data read from {act_mon_file}")

    # Waiting Requests
    print(f"processing {wait_mon_file}")
    if not wait_mon.empty:
        plot_facet_line(wait_mon, 'Timestamp', 'WaitingRequests', 'ServerId', f'{prefix} Wait', f'{log_dir}_{prefix}_wait.mon.pdf')
    else:
        print(f"Error: No data read from {wait_mon_file}")

    # Pending Requests for Client1
    print(f"processing {pending_requests_file}")
    if not pending_requests.empty:
        client1_pending = pending_requests[pending_requests['ClientId'] == 'Client1']
        # Note: R script uses facet_grid(ServerId ~ ClientId), but since we filter by Client1, it's effectively just by ServerId.
        plot_facet_scatter(client1_pending, 'Timestamp', 'PendingRequests', 'ServerId', f'{prefix} Pending', f'{log_dir}_{prefix}_pending.requests.pdf')
    else:
        print(f"Error: No data read from {pending_requests_file}")
    
    # Latency Samples
    print(f"processing {latency_samples_file}")
    if not latency_samples.empty:
        plot_facet_scatter(latency_samples, 'Timestamp', 'LatencySample', 'ServerId', f'{prefix} Latency Samples', f'{log_dir}_{prefix}_latency.samples.pdf', hue='ClientId')
    else:
        print(f"Error: No data read from {latency_samples_file}")

    # Server Side Rate (Histogram of Timestamp)
    plot_histogram(server_rr, 'Timestamp', 'ServerId', f'{prefix} ServerSideRate', f'{log_dir}_{prefix}_ServerSideRate.pdf', binwidth=20)

if __name__ == "__main__":
    main()