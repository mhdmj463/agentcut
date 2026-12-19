(function () {
  var style = getComputedStyle(document.documentElement);
  var accent = style.getPropertyValue('--accent').trim();
  var accent2 = style.getPropertyValue('--accent2').trim();
  var ink = style.getPropertyValue('--ink').trim();
  var muted = style.getPropertyValue('--muted').trim();
  var rule = style.getPropertyValue('--rule').trim();
  var bg2 = style.getPropertyValue('--bg2').trim();
  var font = "InstrumentSans, PingFang SC, Microsoft YaHei, sans-serif";

  function baseText() {
    return {
      color: muted,
      fontFamily: font,
      fontSize: 12
    };
  }

  // ---------- Chart 1: AI 能力成熟度 ----------
  var elM = document.getElementById('chart-maturity');
  if (elM) {
    var m = echarts.init(elM, null, { renderer: 'svg' });
    var items = [
      ['审美与节奏判断', 4.5],
      ['自动粗剪', 5.5],
      ['素材语义检索', 6.2],
      ['画面语义标注', 6.8],
      ['说话人分离', 7.0],
      ['节拍与结构分析', 7.2],
      ['人脸与主体跟踪', 7.6],
      ['AI 抠像 / Matting', 8.0],
      ['语音合成与克隆', 8.2],
      ['镜头切分', 8.5],
      ['字幕时间对齐', 8.8],
      ['语音识别', 9.2]
    ];
    m.setOption({
      animation: false,
      grid: { left: 12, right: 40, top: 10, bottom: 28, containLabel: true },
      tooltip: {
        appendToBody: true,
        backgroundColor: bg2,
        borderColor: rule,
        textStyle: { color: ink, fontFamily: font },
        formatter: function (p) { return p.name + '：' + p.value + ' / 10'; }
      },
      xAxis: {
        type: 'value',
        min: 0,
        max: 10,
        axisLabel: baseText(),
        axisLine: { lineStyle: { color: rule } },
        splitLine: { lineStyle: { color: rule, type: 'dashed' } }
      },
      yAxis: {
        type: 'category',
        data: items.map(function (i) { return i[0]; }),
        axisLabel: Object.assign(baseText(), { color: ink, fontSize: 12 }),
        axisLine: { lineStyle: { color: rule } },
        axisTick: { show: false }
      },
      series: [{
        type: 'bar',
        data: items.map(function (i) {
          return {
            value: i[1],
            itemStyle: {
              color: i[1] >= 8 ? accent2 : (i[1] >= 6.5 ? accent : '#c9a35a')
            }
          };
        }),
        barWidth: '58%',
        label: {
          show: true,
          position: 'right',
          color: muted,
          fontFamily: font,
          fontSize: 11,
          formatter: '{c}'
        }
      }]
    });
    window.addEventListener('resize', function () { m.resize(); });
  }

  // ---------- Chart 2: 能力象限对比 ----------
  var elR = document.getElementById('chart-radar');
  if (elR) {
    var r = echarts.init(elR, null, { renderer: 'svg' });
    r.setOption({
      animation: false,
      color: ['#8f8a80', accent2, accent],
      legend: {
        bottom: 0,
        textStyle: Object.assign(baseText(), { color: ink }),
        itemWidth: 14,
        itemHeight: 8
      },
      tooltip: {
        appendToBody: true,
        backgroundColor: bg2,
        borderColor: rule,
        textStyle: { color: ink, fontFamily: font }
      },
      radar: {
        center: ['50%', '47%'],
        radius: '62%',
        indicator: [
          { name: '基础剪辑完备度', max: 10 },
          { name: 'AI 功能密度', max: 10 },
          { name: '可编程性', max: 10 },
          { name: '素材检索能力', max: 10 },
          { name: '自主编排', max: 10 },
          { name: '本地 / 私有化', max: 10 }
        ],
        axisName: { color: ink, fontFamily: font, fontSize: 12 },
        splitLine: { lineStyle: { color: rule } },
        splitArea: { show: false },
        axisLine: { lineStyle: { color: rule } }
      },
      series: [{
        type: 'radar',
        symbolSize: 4,
        data: [
          { value: [9.5, 9.0, 3.0, 4.0, 5.0, 2.0], name: '剪映' },
          { value: [8.0, 5.0, 7.5, 1.5, 2.0, 9.5], name: 'Concat' },
          { value: [8.5, 8.0, 9.5, 9.0, 9.0, 9.0], name: '本系统（目标）' }
        ],
        areaStyle: { opacity: 0.12 },
        lineStyle: { width: 2 }
      }]
    });
    window.addEventListener('resize', function () { r.resize(); });
  }

  // ---------- Chart 3: 工时分布 ----------
  var elT = document.getElementById('chart-time');
  if (elT) {
    var t = echarts.init(elT, null, { renderer: 'svg' });
    var tasks = [
      ['素材查看与筛选', 22],
      ['粗剪 / 搭结构', 18],
      ['找 B-roll / 补画面', 14],
      ['精剪与节奏', 16],
      ['字幕与配音', 12],
      ['包装 / 调色 / 混音', 10],
      ['审核返工与导出', 8]
    ];
    t.setOption({
      animation: false,
      grid: { left: 12, right: 48, top: 10, bottom: 28, containLabel: true },
      tooltip: {
        appendToBody: true,
        backgroundColor: bg2,
        borderColor: rule,
        textStyle: { color: ink, fontFamily: font },
        formatter: function (p) { return p.name + '：约 ' + p.value + '%'; }
      },
      xAxis: {
        type: 'value',
        max: 25,
        axisLabel: Object.assign(baseText(), { formatter: '{value}%' }),
        axisLine: { lineStyle: { color: rule } },
        splitLine: { lineStyle: { color: rule, type: 'dashed' } }
      },
      yAxis: {
        type: 'category',
        data: tasks.map(function (i) { return i[0]; }),
        axisLabel: Object.assign(baseText(), { color: ink, fontSize: 12 }),
        axisLine: { lineStyle: { color: rule } },
        axisTick: { show: false }
      },
      series: [{
        type: 'bar',
        data: tasks.map(function (i, idx) {
          return {
            value: i[1],
            itemStyle: { color: idx < 3 ? accent : (idx < 5 ? '#c9a35a' : '#b9b0a0') }
          };
        }),
        barWidth: '55%',
        label: {
          show: true,
          position: 'right',
          color: muted,
          fontFamily: font,
          fontSize: 11,
          formatter: '{c}%'
        }
      }]
    });
    window.addEventListener('resize', function () { t.resize(); });
  }
})();
