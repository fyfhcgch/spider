import sys
import os
import yaml
from PyQt5.QtWidgets import (QApplication, QMainWindow, QTabWidget, QWidget, QVBoxLayout,
                            QHBoxLayout, QPushButton, QLabel, QLineEdit, QTextEdit,
                            QTreeWidget, QTreeWidgetItem, QComboBox, QFileDialog,
                            QTableWidget, QTableWidgetItem, QMessageBox, QSplitter)
from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QIcon
import requests
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
import pandas as pd
from sqlalchemy import create_engine
import matplotlib.pyplot as plt

class SpiderThread(QThread):
    """爬虫线程，用于执行爬取任务"""
    signal = pyqtSignal(str, dict)

    def __init__(self, task_config):
        super().__init__()
        self.task_config = task_config

    def run(self):
        try:
            # 发送开始信号
            self.signal.emit('start', {})

            # 根据配置选择爬虫类型
            spider_type = self.task_config.get('type', 'requests')
            if spider_type == 'requests':
                self.run_requests_spider()
            elif spider_type == 'selenium':
                self.run_selenium_spider()
            else:
                self.signal.emit('error', {'message': f'不支持的爬虫类型: {spider_type}'})
                return

            # 发送完成信号
            self.signal.emit('finish', {})
        except Exception as e:
            self.signal.emit('error', {'message': str(e)})

    def run_requests_spider(self):
        """使用requests库进行爬取"""
        url = self.task_config.get('url')
        if not url:
            self.signal.emit('error', {'message': 'URL不能为空'})
            return

        self.signal.emit('info', {'message': f'开始爬取: {url}'})

        # 设置请求头
        headers = self.task_config.get('headers', {})
        if not headers:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
            }

        # 发送请求
        try:
            response = requests.get(url, headers=headers, timeout=10)
            response.raise_for_status()
            self.signal.emit('info', {'message': f'请求成功，状态码: {response.status_code}'})
        except Exception as e:
            self.signal.emit('error', {'message': f'请求失败: {str(e)}'})
            return

        # 解析数据
        parser_type = self.task_config.get('parser', 'css')
        results = []

        if parser_type == 'css':
            # CSS选择器解析
            soup = BeautifulSoup(response.text, 'html.parser')
            items = self.task_config.get('items', [])
            for item in items:
                selector = item.get('selector')
                name = item.get('name', 'unnamed')
                if selector:
                    elements = soup.select(selector)
                    values = [elem.get_text(strip=True) for elem in elements]
                    results.append({name: values})
                    self.signal.emit('info', {'message': f'CSS选择器 {selector} 找到 {len(elements)} 个元素'})

        elif parser_type == 'xpath':
            # XPath解析 (使用lxml)
            from lxml import etree
            try:
                html = etree.HTML(response.text)
                items = self.task_config.get('items', [])
                for item in items:
                    selector = item.get('selector')
                    name = item.get('name', 'unnamed')
                    if selector:
                        elements = html.xpath(selector)
                        values = [elem.strip() if isinstance(elem, str) else elem.get('text', '').strip() for elem in elements]
                        results.append({name: values})
                        self.signal.emit('info', {'message': f'XPath选择器 {selector} 找到 {len(elements)} 个元素'})
            except ImportError:
                self.signal.emit('error', {'message': 'lxml库未安装，请安装: pip install lxml'})
                return

        # 处理结果
        self.handle_results(results)

    def run_selenium_spider(self):
        """使用selenium进行爬取"""
        url = self.task_config.get('url')
        if not url:
            self.signal.emit('error', {'message': 'URL不能为空'})
            return

        self.signal.emit('info', {'message': f'开始使用Selenium爬取: {url}'})

        # 配置Chrome选项
        chrome_options = Options()
        if self.task_config.get('headless', False):
            chrome_options.add_argument('--headless')
            chrome_options.add_argument('--disable-gpu')

        # 启动浏览器
        try:
            driver = webdriver.Chrome(options=chrome_options)
            driver.get(url)
            self.signal.emit('info', {'message': f'成功打开页面: {url}'})

            # 等待页面加载
            import time
            wait_time = self.task_config.get('wait_time', 3)
            time.sleep(wait_time)
            self.signal.emit('info', {'message': f'等待 {wait_time} 秒后开始解析'})

            # 解析数据
            parser_type = self.task_config.get('parser', 'css')
            results = []

            if parser_type == 'css':
                # CSS选择器解析
                items = self.task_config.get('items', [])
                for item in items:
                    selector = item.get('selector')
                    name = item.get('name', 'unnamed')
                    if selector:
                        elements = driver.find_elements_by_css_selector(selector)
                        values = [elem.text.strip() for elem in elements]
                        results.append({name: values})
                        self.signal.emit('info', {'message': f'CSS选择器 {selector} 找到 {len(elements)} 个元素'})

            elif parser_type == 'xpath':
                # XPath解析
                items = self.task_config.get('items', [])
                for item in items:
                    selector = item.get('selector')
                    name = item.get('name', 'unnamed')
                    if selector:
                        elements = driver.find_elements_by_xpath(selector)
                        values = [elem.text.strip() for elem in elements]
                        results.append({name: values})
                        self.signal.emit('info', {'message': f'XPath选择器 {selector} 找到 {len(elements)} 个元素'})

            # 关闭浏览器
            driver.quit()

            # 处理结果
            self.handle_results(results)

        except Exception as e:
            self.signal.emit('error', {'message': f'Selenium爬取失败: {str(e)}'})
            return

    def handle_results(self, results):
        """处理爬取结果"""
        if not results:
            self.signal.emit('warning', {'message': '未找到任何数据'})
            return

        # 合并结果
        merged_data = {}
        for item in results:
            merged_data.update(item)

        # 保存结果
        save_type = self.task_config.get('save_type', 'json')
        save_path = self.task_config.get('save_path', 'results')

        # 确保目录存在
        os.makedirs(os.path.dirname(save_path), exist_ok=True)

        try:
            if save_type == 'json':
                import json
                with open(f'{save_path}.json', 'w', encoding='utf-8') as f:
                    json.dump(merged_data, f, ensure_ascii=False, indent=2)
                self.signal.emit('success', {'message': f'结果已保存至 {save_path}.json'})

            elif save_type == 'csv':
                # 创建DataFrame
                df = pd.DataFrame(merged_data)
                df.to_csv(f'{save_path}.csv', index=False, encoding='utf-8-sig')
                self.signal.emit('success', {'message': f'结果已保存至 {save_path}.csv'})

            elif save_type == 'excel':
                df = pd.DataFrame(merged_data)
                df.to_excel(f'{save_path}.xlsx', index=False)
                self.signal.emit('success', {'message': f'结果已保存至 {save_path}.xlsx'})

            elif save_type == 'database':
                # 数据库配置
                db_config = self.task_config.get('db_config', {})
                if not db_config:
                    self.signal.emit('error', {'message': '数据库配置为空'})
                    return

                # 创建数据库连接
                try:
                    engine = create_engine(
                        f"{db_config.get('driver', 'mysql+pymysql')}://{db_config.get('user')}:{db_config.get('password')}@"
                        f"{db_config.get('host', 'localhost')}:{db_config.get('port', 3306)}/{db_config.get('database')}"
                    )
                    df = pd.DataFrame(merged_data)
                    table_name = db_config.get('table', 'spider_results')
                    df.to_sql(table_name, engine, if_exists='append', index=False)
                    self.signal.emit('success', {'message': f'结果已保存至数据库表 {table_name}'})
                except Exception as e:
                    self.signal.emit('error', {'message': f'数据库保存失败: {str(e)}'})

            else:
                self.signal.emit('error', {'message': f'不支持的保存类型: {save_type}'})

        except Exception as e:
            self.signal.emit('error', {'message': f'保存结果失败: {str(e)}'})

class FlowChartWidget(QWidget):
    """流程图组件"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)

        # 流程图标题
        title_label = QLabel("爬虫流程图设计")
        title_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(title_label)

        # 流程节点列表
        self.node_list = QTreeWidget()
        self.node_list.setHeaderLabel("可用节点")
        self.add_nodes()
        layout.addWidget(self.node_list)

        # 操作按钮
        btn_layout = QHBoxLayout()
        add_btn = QPushButton("添加节点")
        delete_btn = QPushButton("删除节点")
        save_btn = QPushButton("保存流程")
        load_btn = QPushButton("加载流程")

        btn_layout.addWidget(add_btn)
        btn_layout.addWidget(delete_btn)
        btn_layout.addWidget(save_btn)
        btn_layout.addWidget(load_btn)

        layout.addLayout(btn_layout)

        # 流程图显示区域
        self.flow_area = QTextEdit()
        self.flow_area.setReadOnly(True)
        layout.addWidget(self.flow_area)

        # 连接信号槽
        add_btn.clicked.connect(self.add_node)
        delete_btn.clicked.connect(self.delete_node)
        save_btn.clicked.connect(self.save_flow)
        load_btn.clicked.connect(self.load_flow)

    def add_nodes(self):
        """添加可用节点"""
        # 创建根节点
        root = QTreeWidgetItem(self.node_list, ['爬虫节点'])

        # 添加子节点
        QTreeWidgetItem(root, ['URL输入'])
        QTreeWidgetItem(root, ['请求头设置'])
        QTreeWidgetItem(root, ['CSS选择器'])
        QTreeWidgetItem(root, ['XPath选择器'])
        QTreeWidgetItem(root, ['正则表达式'])
        QTreeWidgetItem(root, ['数据保存'])
        QTreeWidgetItem(root, ['循环'])
        QTreeWidgetItem(root, ['条件判断'])

        # 展开所有节点
        self.node_list.expandAll()

    def add_node(self):
        """添加节点到流程"""
        selected_items = self.node_list.selectedItems()
        if not selected_items:
            QMessageBox.warning(self, "警告", "请先选择一个节点")
            return

        selected_item = selected_items[0]
        node_name = selected_item.text(0)

        current_text = self.flow_area.toPlainText()
        new_text = current_text + f"添加节点: {node_name}\n"
        self.flow_area.setText(new_text)

    def delete_node(self):
        """删除流程中的节点"""
        # 简化版实现，实际应用中需要更复杂的逻辑
        current_text = self.flow_area.toPlainText()
        lines = current_text.split('\n')
        if lines:
            lines.pop()
            new_text = '\n'.join(lines)
            self.flow_area.setText(new_text)

    def save_flow(self):
        """保存流程"""
        flow_text = self.flow_area.toPlainText()
        if not flow_text:
            QMessageBox.warning(self, "警告", "流程为空，无法保存")
            return

        file_path, _ = QFileDialog.getSaveFileName(self, "保存流程", ".", "YAML Files (*.yml)")
        if file_path:
            # 这里简化处理，实际应用中需要将流程图转换为配置
            with open(file_path, 'w', encoding='utf-8') as f:
                yaml.dump({'flow': flow_text.split('\n')}, f, allow_unicode=True)
            QMessageBox.information(self, "成功", f"流程已保存至 {file_path}")

    def load_flow(self):
        """加载流程"""
        file_path, _ = QFileDialog.getOpenFileName(self, "加载流程", ".", "YAML Files (*.yml)")
        if file_path:
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = yaml.safe_load(f)
                    flow_lines = data.get('flow', [])
                    flow_text = '\n'.join(flow_lines)
                    self.flow_area.setText(flow_text)
                QMessageBox.information(self, "成功", f"流程已从 {file_path} 加载")
            except Exception as e:
                QMessageBox.critical(self, "错误", f"加载流程失败: {str(e)}")

class ConfigWidget(QWidget):
    """配置组件"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)

        # URL输入
        url_layout = QHBoxLayout()
        url_label = QLabel("目标URL:")
        self.url_input = QLineEdit()
        url_layout.addWidget(url_label)
        url_layout.addWidget(self.url_input)
        layout.addLayout(url_layout)

        # 爬虫类型选择
        type_layout = QHBoxLayout()
        type_label = QLabel("爬虫类型:")
        self.type_combo = QComboBox()
        self.type_combo.addItems(['requests', 'selenium'])
        type_layout.addWidget(type_label)
        type_layout.addWidget(self.type_combo)
        layout.addLayout(type_layout)

        # 解析器选择
        parser_layout = QHBoxLayout()
        parser_label = QLabel("解析器类型:")
        self.parser_combo = QComboBox()
        self.parser_combo.addItems(['css', 'xpath'])
        parser_layout.addWidget(parser_label)
        parser_layout.addWidget(self.parser_combo)
        layout.addLayout(parser_layout)

        # 数据项配置
        items_group = QVBoxLayout()
        items_label = QLabel("数据项配置:")
        items_group.addWidget(items_label)

        # 数据项表格
        self.items_table = QTableWidget(3, 2)
        self.items_table.setHorizontalHeaderLabels(['选择器', '字段名称'])
        items_group.addWidget(self.items_table)

        # 数据项按钮
        items_btn_layout = QHBoxLayout()
        add_item_btn = QPushButton("添加数据项")
        remove_item_btn = QPushButton("删除数据项")
        items_btn_layout.addWidget(add_item_btn)
        items_btn_layout.addWidget(remove_item_btn)
        items_group.addLayout(items_btn_layout)

        layout.addLayout(items_group)

        # 保存配置
        save_layout = QHBoxLayout()
        save_type_label = QLabel("保存类型:")
        self.save_type_combo = QComboBox()
        self.save_type_combo.addItems(['json', 'csv', 'excel', 'database'])
        save_path_label = QLabel("保存路径:")
        self.save_path_input = QLineEdit("results")
        save_layout.addWidget(save_type_label)
        save_layout.addWidget(self.save_type_combo)
        save_layout.addWidget(save_path_label)
        save_layout.addWidget(self.save_path_input)
        layout.addLayout(save_layout)

        # 连接信号槽
        add_item_btn.clicked.connect(self.add_item)
        remove_item_btn.clicked.connect(self.remove_item)

    def add_item(self):
        """添加数据项"""
        row_count = self.items_table.rowCount()
        self.items_table.insertRow(row_count)

    def remove_item(self):
        """删除数据项"""
        selected_rows = set()
        for item in self.items_table.selectedItems():
            selected_rows.add(item.row())

        for row in sorted(selected_rows, reverse=True):
            self.items_table.removeRow(row)

    def get_config(self):
        """获取配置"""
        config = {
            'url': self.url_input.text(),
            'type': self.type_combo.currentText(),
            'parser': self.parser_combo.currentText(),
            'items': [],
            'save_type': self.save_type_combo.currentText(),
            'save_path': self.save_path_input.text()
        }

        # 获取数据项
        for row in range(self.items_table.rowCount()):
            selector_item = self.items_table.item(row, 0)
            name_item = self.items_table.item(row, 1)

            if selector_item and name_item:
                selector = selector_item.text()
                name = name_item.text()
                if selector and name:
                    config['items'].append({'selector': selector, 'name': name})

        return config

class LogWidget(QWidget):
    """日志组件"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)

        # 日志标题
        title_label = QLabel("运行日志")
        title_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(title_label)

        # 日志文本框
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        layout.addWidget(self.log_text)

        # 清空按钮
        clear_btn = QPushButton("清空日志")
        clear_btn.clicked.connect(self.clear_log)
        layout.addWidget(clear_btn)

    def add_log(self, level, message):
        """添加日志"""
        color_map = {
            'info': 'black',
            'success': 'green',
            'warning': 'orange',
            'error': 'red',
            'start': 'blue',
            'finish': 'purple'
        }

        color = color_map.get(level, 'black')
        log_time = pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S')
        log_entry = f'<span style="color:{color}">[{log_time}] [{level.upper()}] {message}</span><br>'

        self.log_text.insertHtml(log_entry)
        self.log_text.verticalScrollBar().setValue(
            self.log_text.verticalScrollBar().maximum()
        )

    def clear_log(self):
        """清空日志"""
        self.log_text.clear()

class SpiderMainWindow(QMainWindow):
    """爬虫工具主窗口"""
    def __init__(self):
        super().__init__()
        self.setWindowTitle("图形化爬虫工具")
        self.setGeometry(100, 100, 1200, 800)

        # 初始化组件
        self.init_ui()

    def init_ui(self):
        # 创建中心部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        # 创建主布局
        main_layout = QVBoxLayout(central_widget)

        # 创建标签页
        self.tab_widget = QTabWidget()

        # 创建流程图标签页
        self.flow_tab = FlowChartWidget()
        self.tab_widget.addTab(self.flow_tab, "流程图设计")

        # 创建配置标签页
        self.config_tab = ConfigWidget()
        self.tab_widget.addTab(self.config_tab, "参数配置")

        # 创建日志标签页
        self.log_tab = LogWidget()
        self.tab_widget.addTab(self.log_tab, "运行日志")

        main_layout.addWidget(self.tab_widget)

        # 创建底部按钮
        btn_layout = QHBoxLayout()
        run_btn = QPushButton("运行爬虫")
        stop_btn = QPushButton("停止爬虫")
        save_config_btn = QPushButton("保存配置")
        load_config_btn = QPushButton("加载配置")

        btn_layout.addWidget(run_btn)
        btn_layout.addWidget(stop_btn)
        btn_layout.addWidget(save_config_btn)
        btn_layout.addWidget(load_config_btn)

        main_layout.addLayout(btn_layout)

        # 连接信号槽
        run_btn.clicked.connect(self.run_spider)
        stop_btn.clicked.connect(self.stop_spider)
        save_config_btn.clicked.connect(self.save_config)
        load_config_btn.clicked.connect(self.load_config)

        # 初始化爬虫线程
        self.spider_thread = None

    def run_spider(self):
        """运行爬虫"""
        if self.spider_thread and self.spider_thread.isRunning():
            QMessageBox.warning(self, "警告", "爬虫正在运行中")
            return

        # 获取配置
        config = self.config_tab.get_config()

        # 验证配置
        if not config['url']:
            QMessageBox.warning(self, "警告", "URL不能为空")
            return

        if not config['items']:
            QMessageBox.warning(self, "警告", "请至少添加一个数据项")
            return

        # 创建爬虫线程
        self.spider_thread = SpiderThread(config)
        self.spider_thread.signal.connect(self.handle_spider_signal)
        self.spider_thread.start()

        self.log_tab.add_log('info', '爬虫开始运行')

    def stop_spider(self):
        """停止爬虫"""
        if self.spider_thread and self.spider_thread.isRunning():
            self.spider_thread.terminate()
            self.spider_thread.wait()
            self.log_tab.add_log('info', '爬虫已停止')
        else:
            QMessageBox.information(self, "提示", "爬虫未在运行")

    def handle_spider_signal(self, signal_type, data):
        """处理爬虫信号"""
        message = data.get('message', '')
        self.log_tab.add_log(signal_type, message)

    def save_config(self):
        """保存配置"""
        config = self.config_tab.get_config()

        file_path, _ = QFileDialog.getSaveFileName(self, "保存配置", ".", "YAML Files (*.yml)")
        if file_path:
            with open(file_path, 'w', encoding='utf-8') as f:
                yaml.dump(config, f, allow_unicode=True)
            QMessageBox.information(self, "成功", f"配置已保存至 {file_path}")

    def load_config(self):
        """加载配置"""
        file_path, _ = QFileDialog.getOpenFileName(self, "加载配置", ".", "YAML Files (*.yml)")
        if file_path:
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    config = yaml.safe_load(f)

                    # 填充配置到界面
                    self.config_tab.url_input.setText(config.get('url', ''))

                    type_index = self.config_tab.type_combo.findText(config.get('type', 'requests'))
                    if type_index != -1:
                        self.config_tab.type_combo.setCurrentIndex(type_index)

                    parser_index = self.config_tab.parser_combo.findText(config.get('parser', 'css'))
                    if parser_index != -1:
                        self.config_tab.parser_combo.setCurrentIndex(parser_index)

                    # 清空数据项表格
                    while self.config_tab.items_table.rowCount() > 0:
                        self.config_tab.items_table.removeRow(0)

                    # 填充数据项
                    items = config.get('items', [])
                    for item in items:
                        row = self.config_tab.items_table.rowCount()
                        self.config_tab.items_table.insertRow(row)
                        self.config_tab.items_table.setItem(row, 0, QTableWidgetItem(item.get('selector', '')))
                        self.config_tab.items_table.setItem(row, 1, QTableWidgetItem(item.get('name', '')))

                    save_type_index = self.config_tab.save_type_combo.findText(config.get('save_type', 'json'))
                    if save_type_index != -1:
                        self.config_tab.save_type_combo.setCurrentIndex(save_type_index)

                    self.config_tab.save_path_input.setText(config.get('save_path', 'results'))

                QMessageBox.information(self, "成功", f"配置已从 {file_path} 加载")
            except Exception as e:
                QMessageBox.critical(self, "错误", f"加载配置失败: {str(e)}")

if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = SpiderMainWindow()
    window.show()
    sys.exit(app.exec_())