#!/usr/bin/env python3
import argparse
import numpy as np
import matplotlib.pyplot as plt
from sklearn.linear_model import LinearRegression
from sklearn.metrics import r2_score, mean_absolute_error, mean_squared_error

# 设置学术绘图样式（兼容 LaTeX，无衬线字体）
plt.rcParams.update({
    "font.size": 10,
    "font.family": "serif",
    "axes.labelsize": 11,
    "axes.titlesize": 12,
    "xtick.labelsize": 10,
    "ytick.labelsize": 10,
    "legend.fontsize": 10,
    "figure.figsize": (4.5, 4.0),  # 单栏图像常用尺寸
    "savefig.dpi": 600,
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.02,
})

def load_and_filter_data(filepath):
    """加载数据并过滤 timestamp > 500 的样本"""
    ids, timestamps, pred_lat, real_lat = [], [], [], []
    with open(filepath, 'r') as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) != 4:
                continue
            try:
                _id = parts[0]
                ts = float(parts[1])
                pred = float(parts[2])
                real = float(parts[3])
                if ts > 500:
                    ids.append(_id)
                    timestamps.append(ts)
                    pred_lat.append(pred)
                    real_lat.append(real)
            except ValueError:
                continue  # 跳过格式错误行
    return np.array(pred_lat), np.array(real_lat)

def plot_latency_fit(pred, real, output_path="latency_fit.pdf"):
    """绘制预测 vs 真实延迟的拟合图"""
    if len(pred) == 0:
        raise ValueError("No data points with timestamp > 500.")

    # 计算拟合线（强制过原点可选，此处用普通线性回归）
    model = LinearRegression()
    model.fit(pred.reshape(-1, 1), real)
    pred_sorted = np.linspace(pred.min(), pred.max(), 300).reshape(-1, 1)
    real_fit = model.predict(pred_sorted)

    xlimit = np.percentile(pred, 99) + 10

    # 计算评估指标
    r2 = r2_score(real, model.predict(pred.reshape(-1, 1)))
    mae = mean_absolute_error(real, model.predict(pred.reshape(-1, 1)))
    rmse = np.sqrt(mean_squared_error(real, model.predict(pred.reshape(-1, 1))))

    # 绘图
    fig, ax = plt.subplots()

    # 散点图
    ax.scatter(pred, real, s=12, alpha=0.6, color='#1f77b4', edgecolors='none', label='Samples')

    # 拟合线
    ax.plot(pred_sorted, real_fit, color='red', linewidth=1.5, label=f'Fit: $R^2$={r2:.3f}')

    # 理想线 y = x（完美预测）
    min_val = min(pred.min(), real.min())
    max_val = max(pred.max(), real.max())
    ax.plot([min_val, max_val], [min_val, max_val], '--', color='gray', linewidth=1.0, label='Ideal ($y=x$)')

    # 标签与图例
    ax.set_xlabel('Predicted Latency (ms)')
    ax.set_ylabel('Real Latency (ms)')
    ax.set_xlim(0, xlimit)
    ax.set_ylim(0, xlimit)
    ax.legend(loc='upper left')
    ax.grid(True, linestyle='--', linewidth=0.5, alpha=0.7)

    # 添加指标文本框（右下角）
    textstr = f'MAE: {mae:.2f}\nRMSE: {rmse:.2f}'
    props = dict(boxstyle='round', facecolor='white', alpha=0.8)
    ax.text(0.98, 0.02, textstr, transform=ax.transAxes, fontsize=9,
            verticalalignment='bottom', horizontalalignment='right', bbox=props)

    # 保存为 PDF（学术首选）和 PNG（备用）
    fig.savefig(output_path, format='pdf')
    fig.savefig(output_path.replace('.pdf', '.png'), format='png')
    print(f"Figure saved to {output_path} and .png")

    plt.show()

def main():
    parser = argparse.ArgumentParser(description="Plot predicted vs real latency with academic style.")
    parser.add_argument("data_file", help="Path to the dataset file")
    parser.add_argument("-o", "--output", default="latency_fit.pdf", help="Output figure path (default: latency_fit.pdf)")
    args = parser.parse_args()

    pred, real = load_and_filter_data(args.data_file)
    plot_latency_fit(pred, real, args.output)

if __name__ == "__main__":
    main()