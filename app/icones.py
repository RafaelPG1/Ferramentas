"""Ícones desenhados em código (sem arquivos de imagem): traço fino, cantos redondos, no estilo neon roxo da interface."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

ROXO, ROSA = "#6d4aff", "#b45cf0"


def _gradiente(lado):
    g = QLinearGradient(0, 0, lado, lado)
    g.setColorAt(0, QColor(ROXO))
    g.setColorAt(1, QColor(ROSA))
    return g


def _tracos(p, nome, u):
    """Desenha o ícone `nome` numa grade de 24 unidades (u = pixels por unidade). Só traços, sem preenchimento."""
    def pt(x, y):
        return QPointF(x * u, y * u)

    if nome == "link":
        for dx in (0, 1):
            p.save()
            p.translate(12 * u, 12 * u)
            p.rotate(-45)
            p.drawRoundedRect(QRectF((-9 + dx * 8) * u, -3.6 * u, 10 * u, 7.2 * u), 3.6 * u, 3.6 * u)
            p.restore()
    elif nome == "baixar":
        p.drawLine(pt(12, 4), pt(12, 15))
        p.drawPolyline(QPolygonF([pt(7.5, 10.5), pt(12, 15), pt(16.5, 10.5)]))
        p.drawPolyline(QPolygonF([pt(5, 17), pt(5, 20), pt(19, 20), pt(19, 17)]))
    elif nome == "arquivo":
        c = QPainterPath()
        c.moveTo(pt(6, 3.5)); c.lineTo(pt(14, 3.5)); c.lineTo(pt(19, 8.5)); c.lineTo(pt(19, 20.5)); c.lineTo(pt(6, 20.5)); c.closeSubpath()
        p.drawPath(c)
        p.drawPolyline(QPolygonF([pt(14, 3.5), pt(14, 8.5), pt(19, 8.5)]))
        p.drawLine(pt(9, 13), pt(16, 13))
        p.drawLine(pt(9, 16.5), pt(14, 16.5))
    elif nome == "copiar":
        p.drawRoundedRect(QRectF(8.5 * u, 8.5 * u, 11 * u, 11 * u), 2.5 * u, 2.5 * u)
        q = QPainterPath()
        q.moveTo(pt(15.5, 5.5)); q.lineTo(pt(15.5, 4.5)); q.quadTo(pt(15.5, 3.5), pt(14.5, 3.5)); q.lineTo(pt(5.5, 3.5))
        q.quadTo(pt(4.5, 3.5), pt(4.5, 4.5)); q.lineTo(pt(4.5, 14.5)); q.quadTo(pt(4.5, 15.5), pt(5.5, 15.5)); q.lineTo(pt(6.5, 15.5))
        p.drawPath(q)
    elif nome == "lixeira":
        p.drawLine(pt(4.5, 7), pt(19.5, 7))
        p.drawPolyline(QPolygonF([pt(9, 7), pt(9, 4.5), pt(15, 4.5), pt(15, 7)]))
        p.drawPolyline(QPolygonF([pt(6.5, 7), pt(7.5, 20), pt(16.5, 20), pt(17.5, 7)]))
        p.drawLine(pt(10.2, 11), pt(10.2, 16))
        p.drawLine(pt(13.8, 11), pt(13.8, 16))
    elif nome == "duplicadas":
        p.drawEllipse(QRectF(3.5 * u, 6.5 * u, 11 * u, 11 * u))
        p.drawEllipse(QRectF(9.5 * u, 6.5 * u, 11 * u, 11 * u))
    elif nome == "renomear":
        p.drawPolygon(QPolygonF([pt(5, 19), pt(5.8, 14.8), pt(15.8, 4.8), pt(19.2, 8.2), pt(9.2, 18.2)]))
        p.drawLine(pt(13.2, 7.4), pt(16.6, 10.8))
    elif nome == "texto":
        p.drawLine(pt(5, 6), pt(19, 6))
        p.drawLine(pt(12, 6), pt(12, 19))
        p.drawLine(pt(9, 19), pt(15, 19))
    elif nome == "legenda":
        p.drawRoundedRect(QRectF(3.5 * u, 5.5 * u, 17 * u, 13 * u), 2.5 * u, 2.5 * u)
        p.drawLine(pt(7, 12), pt(11, 12))
        p.drawLine(pt(13, 12), pt(17, 12))
        p.drawLine(pt(7, 15), pt(9.5, 15))
        p.drawLine(pt(11.5, 15), pt(17, 15))
    elif nome == "backup":
        p.drawEllipse(QRectF(5 * u, 4 * u, 14 * u, 5 * u))
        p.drawLine(pt(5, 6.5), pt(5, 17.5))
        p.drawLine(pt(19, 6.5), pt(19, 17.5))
        p.drawArc(QRectF(5 * u, 15 * u, 14 * u, 5 * u), 180 * 16, 180 * 16)
        p.drawArc(QRectF(5 * u, 9.5 * u, 14 * u, 5 * u), 180 * 16, 180 * 16)
    elif nome == "comparar":
        p.drawRoundedRect(QRectF(3.5 * u, 5 * u, 7 * u, 14 * u), 2 * u, 2 * u)
        p.drawRoundedRect(QRectF(13.5 * u, 5 * u, 7 * u, 14 * u), 2 * u, 2 * u)
        p.drawLine(pt(10.5, 12), pt(13.5, 12))
    elif nome == "disco":
        p.drawEllipse(QRectF(3.5 * u, 3.5 * u, 17 * u, 17 * u))
        p.drawLine(pt(12, 12), pt(12, 3.5))
        p.drawLine(pt(12, 12), pt(19, 16.5))
    elif nome == "audio":
        p.drawLine(pt(4, 10), pt(4, 14))
        p.drawLine(pt(8, 6), pt(8, 18))
        p.drawLine(pt(12, 3.5), pt(12, 20.5))
        p.drawLine(pt(16, 7), pt(16, 17))
        p.drawLine(pt(20, 10), pt(20, 14))
    elif nome == "comprimir":
        p.drawPolyline(QPolygonF([pt(4.5, 9), pt(9, 9), pt(9, 4.5)]))
        p.drawPolyline(QPolygonF([pt(19.5, 9), pt(15, 9), pt(15, 4.5)]))
        p.drawPolyline(QPolygonF([pt(4.5, 15), pt(9, 15), pt(9, 19.5)]))
        p.drawPolyline(QPolygonF([pt(19.5, 15), pt(15, 15), pt(15, 19.5)]))
    elif nome == "cortar":
        p.drawEllipse(QRectF(3.5 * u, 14.5 * u, 5 * u, 5 * u))
        p.drawEllipse(QRectF(3.5 * u, 4.5 * u, 5 * u, 5 * u))
        p.drawLine(pt(8, 9), pt(20, 17.5))
        p.drawLine(pt(8, 15), pt(20, 6.5))
    elif nome == "juntar":
        p.drawRoundedRect(QRectF(3.5 * u, 7.5 * u, 7.5 * u, 9 * u), 2 * u, 2 * u)
        p.drawRoundedRect(QRectF(13 * u, 7.5 * u, 7.5 * u, 9 * u), 2 * u, 2 * u)
        p.drawLine(pt(11, 12), pt(13, 12))
    elif nome == "fila":
        for y in (7, 12, 17):
            p.drawLine(pt(9, y), pt(20, y))
            p.drawPoint(pt(5, y))
    elif nome == "cadeado":
        p.drawRoundedRect(QRectF(5 * u, 10.5 * u, 14 * u, 10 * u), 2 * u, 2 * u)
        p.drawArc(QRectF(7.5 * u, 3.5 * u, 9 * u, 9 * u), 0, 180 * 16)
        p.drawLine(pt(7.5, 8), pt(7.5, 10.5))
        p.drawLine(pt(16.5, 8), pt(16.5, 10.5))
    elif nome == "git":
        for x, y in ((7, 5.5), (7, 18.5), (17, 9)):
            p.drawEllipse(QRectF((x - 2) * u, (y - 2) * u, 4 * u, 4 * u))
        p.drawLine(pt(7, 7.5), pt(7, 16.5))
        p.drawPolyline(QPolygonF([pt(17, 11), pt(17, 13), pt(7, 13)]))
    elif nome == "busca":
        p.drawEllipse(QRectF(4 * u, 4 * u, 12 * u, 12 * u))
        p.drawLine(pt(14, 14), pt(20, 20))
    elif nome == "microfone":
        p.drawRoundedRect(QRectF(9 * u, 3.5 * u, 6 * u, 10.5 * u), 3 * u, 3 * u)
        p.drawArc(QRectF(5.5 * u, 7 * u, 13 * u, 11 * u), 180 * 16, 180 * 16)
        p.drawLine(pt(12, 18), pt(12, 21))
        p.drawLine(pt(8.5, 21), pt(15.5, 21))
    elif nome == "livro":
        p.drawPolyline(QPolygonF([pt(12, 6), pt(5, 4.5), pt(5, 18.5), pt(12, 20), pt(19, 18.5), pt(19, 4.5), pt(12, 6)]))
        p.drawLine(pt(12, 6), pt(12, 20))
    elif nome == "resumo":
        p.drawLine(pt(5, 6), pt(19, 6))
        p.drawLine(pt(5, 11), pt(19, 11))
        p.drawLine(pt(5, 16), pt(14, 16))
        p.drawLine(pt(5, 21), pt(10, 21))
    elif nome == "casa":
        p.drawPolygon(QPolygonF([pt(3.5, 11), pt(12, 3.5), pt(20.5, 11), pt(18.5, 11), pt(18.5, 20.5), pt(5.5, 20.5), pt(5.5, 11)]))
        p.drawLine(pt(10, 20.5), pt(10, 14))
        p.drawLine(pt(14, 20.5), pt(14, 14))
    elif nome == "dividir":
        p.drawRoundedRect(QRectF(3.5 * u, 5 * u, 7 * u, 14 * u), 2 * u, 2 * u)
        p.drawRoundedRect(QRectF(13.5 * u, 5 * u, 7 * u, 14 * u), 2 * u, 2 * u)
        p.drawLine(pt(12, 3), pt(12, 21))
    elif nome == "organizar":
        p.drawRoundedRect(QRectF(3.5 * u, 5 * u, 17 * u, 14 * u), 2 * u, 2 * u)
        for y in (10, 14):
            p.drawLine(pt(7, y), pt(17, y))
    elif nome == "bateria":
        p.drawRoundedRect(QRectF(3 * u, 7.5 * u, 15 * u, 9 * u), 2 * u, 2 * u)
        p.drawLine(pt(21, 10.5), pt(21, 13.5))
        p.drawLine(pt(7, 12), pt(14, 12))
    elif nome == "inicio":
        p.drawEllipse(QRectF(4 * u, 4 * u, 16 * u, 16 * u))
        p.drawLine(pt(12, 3), pt(12, 12))
    elif nome == "atualizar":
        p.drawArc(QRectF(4 * u, 4 * u, 16 * u, 16 * u), 40 * 16, 280 * 16)
        p.drawPolyline(QPolygonF([pt(16, 3.5), pt(19.5, 7), pt(15.5, 8.5)]))
    elif nome == "saude":
        p.drawPolyline(QPolygonF([pt(3, 12), pt(8, 12), pt(10.5, 6), pt(13.5, 18), pt(16, 12), pt(21, 12)]))
    elif nome == "memoria":
        p.drawRoundedRect(QRectF(3 * u, 7 * u, 18 * u, 10 * u), 1.5 * u, 1.5 * u)
        for x in (7, 11, 15):
            p.drawLine(pt(x, 17), pt(x, 20))
    elif nome == "reparo":
        p.drawLine(pt(5, 19), pt(14, 10))
        p.drawEllipse(QRectF(12 * u, 3.5 * u, 7 * u, 7 * u))
    elif nome == "instalar":
        p.drawPolygon(QPolygonF([pt(12, 3), pt(20, 7.5), pt(20, 16.5), pt(12, 21), pt(4, 16.5), pt(4, 7.5)]))
        p.drawPolyline(QPolygonF([pt(4, 7.5), pt(12, 12), pt(20, 7.5)]))
        p.drawLine(pt(12, 12), pt(12, 21))


def icone(nome, lado=22, cor="#9a96c8"):
    pm = QPixmap(lado * 2, lado * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(cor), 1.8 * lado * 2 / 24)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    _tracos(p, nome, lado * 2 / 24)
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def icone_de_menu(nome):
    ic = QIcon()
    ic.addPixmap(icone(nome, 22, "#9a96c8"), QIcon.Normal)
    ic.addPixmap(icone(nome, 22, "#ffffff"), QIcon.Selected)
    ic.addPixmap(icone(nome, 22, "#ffffff"), QIcon.Active)
    return ic


def cartao(nome, lado=56):
    """Quadrado arredondado em degradê roxo com o ícone branco (cabeçalho das páginas)."""
    pm = QPixmap(lado * 2, lado * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(_gradiente(lado * 2)))
    p.drawRoundedRect(QRectF(0, 0, lado * 2, lado * 2), lado * 0.5, lado * 0.5)
    ic = icone(nome, int(lado * 0.55), "#ffffff")
    d = (lado * 2 - ic.width()) / 2
    p.drawPixmap(QRectF(d, d, ic.width(), ic.width()), ic, QRectF(ic.rect()))   # ic tem escala 2: desenha em pixels reais
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def logo(lado=40):
    pm = QPixmap(lado * 2, lado * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(_gradiente(lado * 2)))
    u = lado * 2 / 24
    p.drawRoundedRect(QRectF(0, 0, lado * 2, lado * 2), lado * 0.6, lado * 0.6)
    p.setBrush(QColor("#ffffff"))
    p.drawPolygon(QPolygonF([QPointF(9 * u, 7 * u), QPointF(18.5 * u, 12 * u), QPointF(9 * u, 17 * u)]))
    p.end()
    pm.setDevicePixelRatio(2)
    return pm
