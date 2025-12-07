import matplotlib.pyplot as plt
import numpy as np

# 设置学术绘图样式
plt.rcParams.update({
    "font.size": 12,
    "font.family": "serif",
    "axes.labelsize": 13,
    "axes.titlesize": 14,
    "legend.fontsize": 12,
    "xtick.labelsize": 11,
    "ytick.labelsize": 11,
    "figure.figsize": (8, 5),
    "savefig.dpi": 600,
    "savefig.bbox": "tight"
})
# 初始化数据，用1.0作为默认P99延迟
algorithm_names = ['PALB', 'PALB-fixed-fast', 'PALB-fixed-slow', 'Prequal']
utilizations = ['Low', 'Medium', 'High', 'Very High']

# 创建一个字典来存储每个算法在不同利用率下的P99延迟，默认值为1.0
data = {algo: [1.0] * len(utilizations) for algo in algorithm_names}

algorithm_colors = {
    'PALB': '#66B266',  
    'PALB-fixed-fast': '#FF9999',  
    'PALB-fixed-slow': '#66B2FF', 
    'Prequal': '#6666FF'   # 浅橙色
}
# 8EDFFF
# 示例：手动填充一些数据点
# 这里应该替换为你自己的实际数据
data['PALB'] = [15.63956685, 15.8460455, 17.16278329, 20.87831675]
data['PALB-fixed-fast'] = [17.02460557, 17.151818, 30.86986142, 45.04037873]
data['PALB-fixed-slow'] = [35.63494888, 38.52044127, 40.23328414, 50.25230198]
data['Prequal'] = [14.9695476, 18.06485412, 28.01179039, 42.16463934]

# 设置柱状图的位置和宽度
bar_width = 0.2
r = np.arange(len(utilizations))

# 绘制图形
fig, ax = plt.subplots()
for i, (name, latencies) in enumerate(data.items()):
    ax.bar(r + i*bar_width, latencies, width=bar_width, label=name, color=algorithm_colors[name])

# 添加标题和标签
ax.set_xlabel('Utilization')
ax.set_ylabel('P99 Latency')
ax.set_title('P99 Latency by Algorithm and Utilization')
ax.set_xticks(r + bar_width * (len(algorithm_names) - 1) / 2)
ax.set_xticklabels(utilizations)
ax.legend()
# 显示图表
plt.grid(linestyle='--', linewidth=0.5)
plt.tight_layout()
plt.savefig("p99_latency_by_algorithm_and_utilization.png")
plt.savefig("p99_latency_by_algorithm_and_utilization.pdf")
plt.show()