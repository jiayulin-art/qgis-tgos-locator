# -*- coding: utf-8 -*-
import os.path
import requests
from qgis.PyQt.QtCore import QCoreApplication, Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QInputDialog

from .resources import *
from .tgos_locator_dialog import TGOSLocatorDialog

class TGOSLocator:
    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self.actions = []
        self.menu = u'&TGOS Locator'
        self.dlg = None
        self.temp_marker = None
        self.first_start = True

    def tr(self, message):
        return QCoreApplication.translate('TGOSLocator', message)

    def initGui(self):
        icon_path = ':/plugins/tgos_locator/icon.png'
        self.add_action(icon_path, text=u'地址精確定位', callback=self.run, parent=self.iface.mainWindow())

    def add_action(self, icon_path, text, callback, parent=None):
        icon = QIcon(icon_path)
        action = QAction(icon, text, parent)
        action.triggered.connect(callback)
        self.iface.addToolBarIcon(action)
        self.iface.addPluginToMenu(self.menu, action)
        self.actions.append(action)
        return action

    def unload(self):
        for action in self.actions:
            self.iface.removePluginMenu(self.menu, action)
            self.iface.removeToolBarIcon(action)
        if self.temp_marker:
            self.iface.mapCanvas().scene().removeItem(self.temp_marker)

    def run(self):
        if self.first_start:
            self.first_start = False
            self.dlg = TGOSLocatorDialog()

        result = self.dlg.exec_()
        if not result: return

        address = self.dlg.address_input.text().strip()
        if not address: return

        from qgis.core import QgsPointXY, QgsProject, QgsCoordinateReferenceSystem, QgsCoordinateTransform
        from qgis.gui import QgsVertexMarker

        # 這裡改回 Nominatim，並加上強大的 User-Agent 避免被擋
        url = "https://nominatim.openstreetmap.org/search"
        params = {
            "q": f"{address}, Taiwan",
            "format": "json",
            "limit": 5,
            "viewbox": "119.3,25.4,122.3,21.7",
            "bounded": 1
        }
        headers = {'User-Agent': 'MyQGISPlugin_Jiayu_Project'}

        try:
            r = requests.get(url, params=params, headers=headers, timeout=10)
            
            # 檢查是否被阻擋 (403/429)
            if r.status_code != 200:
                self.iface.messageBar().pushMessage(u"提示", u"伺服器忙碌中，請等 3 秒後再試", level=1)
                return

            if not r.text:
                self.iface.messageBar().pushMessage(u"提示", u"查無結果", level=1)
                return

            data = r.json()

            if not data:
                self.iface.messageBar().pushMessage(u"搜尋失敗", u"台灣境內查無此地址", level=1)
                return

            # 多筆選擇邏輯
            if len(data) > 1:
                options = [d.get('display_name', u'未知位置') for d in data]
                item, ok = QInputDialog.getItem(self.dlg, u"選擇位置", u"找到多個相近地址：", options, 0, False)
                if ok and item:
                    target = data[options.index(item)]
                else: return
            else:
                target = data[0]

            lon, lat = float(target['lon']), float(target['lat'])
            point_wgs = QgsPointXY(lon, lat)
            dest_crs = self.iface.mapCanvas().mapSettings().destinationCrs()
            src_crs = QgsCoordinateReferenceSystem("EPSG:4326")
            xform = QgsCoordinateTransform(src_crs, dest_crs, QgsProject.instance())
            point = xform.transform(point_wgs)

            # 標記
            if self.temp_marker: self.iface.mapCanvas().scene().removeItem(self.temp_marker)
            self.temp_marker = QgsVertexMarker(self.iface.mapCanvas())
            self.temp_marker.setCenter(point)
            self.temp_marker.setColor(Qt.red)
            self.temp_marker.setIconType(QgsVertexMarker.ICON_X)
            self.temp_marker.setPenWidth(3)

            # 跳轉
            self.iface.mapCanvas().setCenter(point)
            self.iface.mapCanvas().zoomScale(5000)
            self.iface.mapCanvas().refresh()
            self.iface.messageBar().pushMessage(u"成功", f"位置: {target['display_name'][:30]}...", level=0)

        except Exception as e:
            # 捕獲 JSON 錯誤，不再顯示 CRITICAL
            if "Expecting value" in str(e):
                self.iface.messageBar().pushMessage(u"提示", u"請求頻率過快，請稍等一下", level=1)
            else:
                self.iface.messageBar().pushMessage(u"連線異常", str(e), level=2)