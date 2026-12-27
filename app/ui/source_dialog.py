"""Manage approved on-device VOD interfaces without showing credentials."""
import time
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox,
                               QFileDialog, QHBoxLayout, QHeaderView, QLineEdit,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout)

from app.sources.config import preview, read_file
from app.sources.health import byte_label
from app.sources.search import Jobs
from app.sources.transport import SourceError, https_url
from app.ui.shell import label


def _table(metrics=False):
    names = ["站点", "接口主机", "检索与换源", "状态"]
    if metrics:
        names.extend(("抽样结果", "接口耗时", "样本速度", "接收总量"))
    table = QTableWidget(0, len(names))
    table.setHorizontalHeaderLabels(names)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setShowGrid(False)
    table.setStyleSheet("QTableWidget { background:white; border:1px solid #e9e0d8; }"
                        "QTableWidget::item:selected { background:#eedbc9; color:#503d30; }"
                        "QHeaderView::section { background:#f3ece6; padding:6px; border:none; }")
    header = table.horizontalHeader()
    header.setMinimumSectionSize(82)
    header.setSectionResizeMode(QHeaderView.Stretch)
    for col in range(2, len(names)):
        header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
    table.verticalHeader().hide()
    return table


def _fill(table, sites):
    table.setRowCount(0)
    table.setRowCount(len(sites))
    for row, site in enumerate(sites):
        flags = " / ".join(name for name, allowed in (
            ("搜索", site.searchable), ("快速", site.allows(quick=True)),
            ("换源", site.allows(automatic=True))) if allowed) or "仅详情"
        for col, value in enumerate((site.name, urlsplit(site.api).netloc, flags,
                                     "启用" if site.enabled else "停用")):
            item = QTableWidgetItem(value)
            if col >= 2:
                item.setTextAlignment(Qt.AlignCenter)
            item.setToolTip("%s · %s 秒" % (site.key, site.timeout) if col == 0 else value)
            table.setItem(row, col, item)


class ImportPreview(QDialog):
    def __init__(self, data, store, parent):
        super().__init__(parent)
        self.setWindowTitle("确认导入片源")
        self.resize(670, 460)
        self.data, self.store = data, store
        layout = QVBoxLayout(self)
        layout.addWidget(label("导入预览", "cardTitle"))
        layout.addWidget(label("请核对站点和主机，只导入你信任且有权访问的接口。"
                               "搜索时会向所选站点发送关键词。", "subtle", True))
        self.table = _table()
        layout.addWidget(self.table, 1)
        self.replace = QCheckBox("替换全部现有站点（默认只追加新站点）")
        self.replace.setEnabled(bool(store.sites))
        layout.addWidget(self.replace)
        self.summary = label("")
        layout.addWidget(self.summary)
        self.issues = label("", "subtle", True)
        layout.addWidget(self.issues)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.confirm = buttons.button(QDialogButtonBox.Ok)
        self.confirm.setText("确认导入")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.replace.toggled.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.imports = preview(self.data, () if self.replace.isChecked() else self.store.sites)
        _fill(self.table, self.imports.sites)
        self.summary.setText("可导入 %d 站  ·  重复 %d 项  ·  跳过 %d 项" %
                             (len(self.imports.sites), self.imports.duplicates, self.imports.skipped))
        issues = self.imports.issues
        self.issues.setText("\n".join(issues[:3]) + ("\n悬停查看更多原因" if len(issues) > 3 else ""))
        self.issues.setToolTip("\n".join(issues))
        self.confirm.setEnabled(bool(self.imports.sites))


class SourceDialog(QDialog):
    fetched = Signal(object)
    measured = Signal(object)
    sites_changed = Signal()

    def __init__(self, store, provider, parent):
        super().__init__(parent)
        self.setWindowTitle("片源管理")
        self.resize(984, 584)
        self.store, self.provider = store, provider
        self.jobs = Jobs()
        self.probes = Jobs(4)
        self.checking = set()
        self.errors = {}
        self.fetched.connect(self._downloaded, Qt.QueuedConnection)
        self.measured.connect(self._measured, Qt.QueuedConnection)
        self.finished.connect(self._shutdown)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(label("本机片源", "cardTitle"))
        top.addStretch()
        self.probe_one = QPushButton("检测所选")
        self.probe_all = QPushButton("检测全部")
        self.probe_one.clicked.connect(lambda: self._probe(False))
        self.probe_all.clicked.connect(lambda: self._probe(True))
        self.toggle = QPushButton("停用")
        self.toggle.clicked.connect(self._toggle)
        self.remove = QPushButton("移除")
        self.remove.clicked.connect(self._remove)
        self.local = QPushButton("导入 JSON")
        self.local.setObjectName("primary")
        self.local.clicked.connect(self._local)
        for button in (self.probe_one, self.probe_all, self.toggle, self.remove, self.local):
            top.addWidget(button)
        layout.addLayout(top)
        self.table = _table(metrics=True)
        self.table.itemSelectionChanged.connect(self._selected)
        layout.addWidget(self.table, 1)
        self.metric_info = label("", "subtle", True)
        layout.addWidget(self.metric_info)
        layout.addWidget(label("检测会读取目录、必要的详情与清单，每站最多抽取 256 KiB 视频。"
                               "速度仅代表该样本，接收总量为本次启动以来的响应内容。", "subtle", True))
        layout.addWidget(label("支持 type=1 的 sites 配置，最多 128 站、2 MiB。"
                               "不执行脚本，不使用登录信息或自定义请求头。", "subtle", True))
        row = QHBoxLayout()
        self.address = QLineEdit()
        self.address.setPlaceholderText("可选 · 输入可信的 HTTPS 订阅地址")
        self.address.setMaxLength(8192)
        self.address.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        self.address.setText(store.subscription)
        self.fetch = QPushButton("获取预览")
        self.fetch.clicked.connect(self._fetch)
        self.forget = QPushButton("忘记订阅")
        self.forget.clicked.connect(self._forget)
        row.addWidget(self.address, 1)
        row.addWidget(self.fetch)
        row.addWidget(self.forget)
        layout.addLayout(row)
        self.status = label("订阅仅在点击获取时访问。确认导入后，地址保存在本机。", "subtle", True)
        layout.addWidget(self.status)
        done = QPushButton("完成")
        done.clicked.connect(self.accept)
        layout.addWidget(done, 0, Qt.AlignRight)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._metrics)
        self.timer.start(1000)
        self._refresh()

    def _shutdown(self):
        self.timer.stop()
        self.probes.close()
        self.jobs.close()

    def _refresh(self):
        self.probes.cancel()
        self.checking.clear()
        self.errors.clear()
        _fill(self.table, self.store.sites)
        self.forget.setEnabled(bool(self.store.subscription))
        if self.store.sites:
            self.table.selectRow(0)
        self._selected()
        self._metrics()

    def _selected(self):
        index = self.table.currentRow()
        selected = 0 <= index < len(self.store.sites)
        self.toggle.setEnabled(selected)
        self.remove.setEnabled(selected)
        self.probe_one.setEnabled(selected and not self.checking and self.store.sites[index].allows())
        self.probe_all.setEnabled(bool(self.checking) or any(s.allows() for s in self.store.sites))
        self.probe_all.setText("停止检测" if self.checking else "检测全部")
        if selected:
            self.toggle.setText("停用" if self.store.sites[index].enabled else "启用")
        self._info()

    def _probe(self, all_sites):
        if self.checking:
            self.probes.cancel()
            self.checking.clear()
        else:
            sites = [s for i, s in enumerate(self.store.sites)
                     if s.allows() and (all_sites or i == self.table.currentRow())]
            if not sites:
                return
            self.checking.update(sites)
            self.probes.submit(sites, self.provider.probe, self.measured.emit)
        self._selected()
        self._metrics()

    def _measured(self, result):
        if result.token is not self.probes.token:
            return
        self.checking.discard(result.item)
        self.errors[result.item] = result.error
        if not self.checking:
            self.probes.cancel()
        self._selected()
        self._metrics()

    def _info(self):
        index = self.table.currentRow()
        if not 0 <= index < len(self.store.sites):
            self.metric_info.setText("导入可搜索的站点后，可以检测接口和样片。")
            return
        site = self.store.sites[index]
        m = self.provider.health.snapshot(site)
        when = time.strftime("%H:%M:%S", time.localtime(m.checked)) if m.checked else "未检测"
        note = self.errors.get(site) or m.reason
        if site in self.checking:
            note = "正在检测…"
        elif not site.allows():
            note = "仅检测启用且允许搜索的站点"
        speed = byte_label(m.playback_bps) + "/s" if m.playback_bps else "—"
        self.metric_info.setText("上次检测 %s    样本 %s    播放接收 %s    近期下载 %s    缓冲 %d 次    %s" %
                                 (when, byte_label(m.probe_bytes), byte_label(m.playback_bytes),
                                  speed, m.stalls, note))

    def _metrics(self):
        for i, site in enumerate(self.store.sites):
            m = self.provider.health.snapshot(site)
            status = "检测中…" if site in self.checking else m.status
            if not site.allows():
                status = "不检测"
            elif self.errors.get(site) and site not in self.checking:
                status = "检测失败"
            for j, text in enumerate((status, m.latency, m.speed, byte_label(m.payload_bytes)), 4):
                cell = self.table.item(i, j)
                if cell is None:
                    cell = QTableWidgetItem()
                    cell.setTextAlignment(Qt.AlignCenter)
                    self.table.setItem(i, j, cell)
                if cell.text() != text:
                    cell.setText(text)
                cell.setToolTip(self.errors.get(site) or m.reason or text)
        self._info()

    def _change(self, operation, *args):
        previous = self.store.sites
        try:
            operation(*args)
        except SourceError as exc:
            self.status.setText(str(exc))
            return False
        self._refresh()
        if previous != self.store.sites:
            self.sites_changed.emit()
        self.status.setText("已保存到本机")
        return True

    def _toggle(self):
        item = self.store.sites[self.table.currentRow()]
        self._change(self.store.enable, item.key, not item.enabled)

    def _remove(self):
        item = self.store.sites[self.table.currentRow()]
        if QMessageBox.question(self, "移除片源", "从本机移除选中的站点？") == QMessageBox.Yes:
            self._change(self.store.remove, item.key)

    def _forget(self):
        if self._change(self.store.forget_subscription):
            self.address.clear()

    def _local(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入本地片源", "", "JSON 配置 (*.json)")
        if path:
            try:
                self._preview(read_file(path))
            except SourceError as exc:
                self.status.setText(str(exc))

    def _busy(self, busy):
        self.address.setEnabled(not busy)
        self.local.setEnabled(not busy)
        self.forget.setEnabled(not busy and bool(self.store.subscription))
        self.fetch.setText("取消" if busy else "获取预览")

    def _fetch(self):
        if self.jobs.token:
            self.jobs.cancel()
            self._busy(False)
            self.status.setText("已取消，保留原片源")
            return
        try:
            url = https_url(self.address.text().strip())
        except SourceError as exc:
            self.status.setText(str(exc))
            return
        self._busy(True)
        self.status.setText("正在读取订阅…")
        self.jobs.submit([url], self.provider.subscription, self.fetched.emit)

    def _downloaded(self, result):
        if result.token is not self.jobs.token:
            return
        self.jobs.cancel()
        self._busy(False)
        if result.error:
            self.status.setText(result.error + "，保留原片源")
            return
        self._preview(result.value, result.item)

    def _preview(self, data, subscription=None):
        try:
            dialog = ImportPreview(data, self.store, self)
            previous = self.store.sites
            if dialog.exec() == QDialog.Accepted and self.store.apply(
                    dialog.imports, append=not dialog.replace.isChecked(), subscription=subscription):
                self.status.setText("已导入 %d 个站点" % len(dialog.imports.sites))
                self._refresh()
                if previous != self.store.sites:
                    self.sites_changed.emit()
            else:
                self.status.setText("未导入，保留原片源")
            dialog.deleteLater()
        except SourceError as exc:
            self.status.setText(str(exc) + "，保留原片源")
