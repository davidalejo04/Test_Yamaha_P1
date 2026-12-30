"""Pruebas de las funciones puras de app.py (spec 001)."""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app  # noqa: E402


HOY = datetime(2026, 12, 29, 9, 0, 0)


# --- T1: ventana vigente y fechas -------------------------------------------------


def test_en_ventana_oficial_dias_configurables():
    hace_80_dias = HOY - timedelta(days=80)
    assert app.en_ventana_oficial(hace_80_dias, HOY) is False
    assert app.en_ventana_oficial(hace_80_dias, HOY, app.DIAS_CUENTAS_OFICIALES_X) is True
    assert app.en_ventana_oficial(HOY - timedelta(days=91), HOY, app.DIAS_CUENTAS_OFICIALES_X) is False


def test_ventana_es_de_ocho_dias():
    inicio, fin = app.calcular_ventana(HOY)
    assert inicio == datetime(2026, 12, 21, 9, 0, 0)
    assert fin == HOY


def test_en_ventana_limites_inclusivos():
    ventana = app.calcular_ventana(HOY)
    inicio, fin = ventana
    assert app.en_ventana(inicio, ventana) is True
    assert app.en_ventana(fin, ventana) is True
    assert app.en_ventana(inicio - timedelta(seconds=1), ventana) is False
    assert app.en_ventana(fin + timedelta(seconds=1), ventana) is False


def test_en_ventana_fecha_futura_fuera():
    ventana = app.calcular_ventana(HOY)
    assert app.en_ventana(HOY + timedelta(hours=1), ventana) is False


def test_en_ventana_oficial_ultimos_30_dias():
    assert app.en_ventana_oficial(HOY, HOY) is True
    assert app.en_ventana_oficial(HOY - timedelta(days=30), HOY) is True
    assert app.en_ventana_oficial(HOY - timedelta(days=30, seconds=1), HOY) is False
    assert app.en_ventana_oficial(HOY + timedelta(seconds=1), HOY) is False


def test_parsear_fecha_iso_con_zona():
    assert app.parsear_fecha_iso("2026-12-20T15:30:00.000Z") == datetime(2026, 12, 20, 15, 30, 0)
    assert app.parsear_fecha_iso("2026-12-20T10:30:00-05:00") == datetime(2026, 12, 20, 15, 30, 0)
    assert app.parsear_fecha_iso("2026-12-20T15:30:00+00:00") == datetime(2026, 12, 20, 15, 30, 0)


def test_parsear_fecha_iso_sin_zona_se_asume_utc():
    assert app.parsear_fecha_iso("2026-12-20T15:30:00") == datetime(2026, 12, 20, 15, 30, 0)


@pytest.mark.parametrize("texto", ["", "   ", "no es una fecha", "2026-13-45T99:00:00", None])
def test_parsear_fecha_iso_invalida_devuelve_none(texto):
    assert app.parsear_fecha_iso(texto) is None


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("hace 20 minutos", HOY - timedelta(minutes=20)),
        ("hace 2 horas", HOY - timedelta(hours=2)),
        ("hace 1 día", HOY - timedelta(days=1)),
        ("hace 3 días", HOY - timedelta(days=3)),
        ("hace un día", HOY - timedelta(days=1)),
        ("hace una hora", HOY - timedelta(hours=1)),
        ("hace 1 semana", HOY - timedelta(days=7)),
        ("hace 2 semanas", HOY - timedelta(days=14)),
        ("hace 1 mes", HOY - timedelta(days=30)),
        ("hace 1 año", HOY - timedelta(days=365)),
        ("HACE 2 DÍAS", HOY - timedelta(days=2)),
        ("hace un momento", HOY),
    ],
)
def test_parsear_fecha_relativa_espanol(texto, esperado):
    assert app.parsear_fecha_relativa(texto, HOY) == esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("2 days ago", HOY - timedelta(days=2)),
        ("a day ago", HOY - timedelta(days=1)),
        ("an hour ago", HOY - timedelta(hours=1)),
        ("3 weeks ago", HOY - timedelta(days=21)),
        ("just now", HOY),
    ],
)
def test_parsear_fecha_relativa_ingles(texto, esperado):
    assert app.parsear_fecha_relativa(texto, HOY) == esperado


@pytest.mark.parametrize("texto", ["", "hace mucho", "12 dic 2026", "ayer", None])
def test_parsear_fecha_relativa_no_reconocida_devuelve_none(texto):
    assert app.parsear_fecha_relativa(texto, HOY) is None


# --- T2: texto, cuentas oficiales, numeros, idioma e id sintetico -----------------


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("  Hola   MUNDO  ", "hola mundo"),
        ("Canción para mi moto", "cancion para mi moto"),
        ("Yamaha\tMT-07\n2026", "yamaha mt-07 2026"),
        ("", ""),
        (None, ""),
    ],
)
def test_normalizar_texto(texto, esperado):
    assert app.normalizar_texto(texto) == esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("YAMAHA", True),
        ("Yamaha!", True),
        ("#yamaha", True),
        ("yamahacolombia", True),
        ("Me encanta mi Yamaha MT-07", True),
        ("Yámaha", True),
        ("Yam aha", False),
        ("Otra marca", False),
        ("", False),
        (None, False),
    ],
)
def test_menciona_yamaha(texto, esperado):
    assert app.menciona_yamaha(texto) is esperado


@pytest.mark.parametrize(
    ("usuario", "esperado"),
    [
        ("@YamahaColombia", "yamahacolombia"),
        ("yamahacolombia", "yamahacolombia"),
        ("yamahacolombia/", "yamahacolombia"),
        ("https://x.com/yamahacolombia", "yamahacolombia"),
        ("https://x.com/yamahacolombia/", "yamahacolombia"),
        ("https://x.com/yamahacolombia?s=21", "yamahacolombia"),
        ("x.com/yamahacolombia", "yamahacolombia"),
        ("https://www.instagram.com/yamahacolombia/?hl=es", "yamahacolombia"),
        ("https://www.youtube.com/@YamahaMotorColombia", "yamahamotorcolombia"),
        ("https://www.youtube.com/@YamahaMotorColombia/videos", "yamahamotorcolombia"),
        ("https://x.com/Alguien/status/12345", "alguien"),
        ("", ""),
        (None, ""),
    ],
)
def test_normalizar_usuario(usuario, esperado):
    assert app.normalizar_usuario(usuario) == esperado


@pytest.mark.parametrize(
    ("red", "usuario", "esperado"),
    [
        ("x", "@YamahaColombia", True),
        ("x", "https://x.com/yamahacolombia", True),
        ("instagram", "https://www.instagram.com/yamahacolombia/?hl=es", True),
        ("instagram", "@yamahacolombia", True),
        ("youtube", "@YamahaMotorColombia", True),
        ("youtube", "https://www.youtube.com/@YamahaMotorColombia/videos", True),
        ("x", "@otracuenta", False),
        ("youtube", "@yamahacolombia", False),
        ("facebook", "yamahacolombia", False),
        ("x", "", False),
        ("x", None, False),
    ],
)
def test_es_cuenta_oficial(red, usuario, esperado):
    assert app.es_cuenta_oficial(red, usuario) is esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("1,2 mil", 1200),
        ("12 mil", 12000),
        ("1.234", 1234),
        ("1,5 M", 1500000),
        ("2 K", 2000),
        ("1.2M", 1200000),
        ("1.5K", 1500),
        ("1,2 M", 1200000),
        ("1 millón", 1000000),
        ("2 millones", 2000000),
        ("1.234.567", 1234567),
        ("1.234,6", 1235),
        ("1,234", 1234),
        ("0", 0),
        (" 3 van  ", 3),
        ("Sin datos", None),
        ("Sin me gusta", None),
        ("", None),
        (None, None),
    ],
)
def test_parsear_numero(texto, esperado):
    assert app.parsear_numero(texto) == esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Me encanta mi Yamaha, es la mejor moto que he tenido", "es"),
        ("I love my new Yamaha, it is the best bike I have ever had", "en"),
        ("Eu amo minha Yamaha, é a melhor moto que eu já tive", "pt"),
        ("Obrigado, Yamaha! A moto é incrível", "pt"),
        ("¡Qué buena moto, Yamaha!", "es"),
        ("Yamaha", "desconocido"),
        ("123 456 !!!", "desconocido"),
        ("", "desconocido"),
        (None, "desconocido"),
    ],
)
def test_detectar_idioma(texto, esperado):
    assert app.detectar_idioma(texto) == esperado


def test_id_comentario_sintetico_es_determinista():
    args = ("instagram", "ABC123", "@alguien", "2026-12-27T10:00:00+00:00", "Me encanta")
    primero = app.id_comentario_sintetico(*args)
    segundo = app.id_comentario_sintetico(*args)
    assert primero == segundo
    assert primero.startswith("sint-")
    assert len(primero) == len("sint-") + 36


@pytest.mark.parametrize(
    "cambio",
    [
        ("x", "ABC123", "@alguien", "2026-12-27T10:00:00+00:00", "Me encanta"),
        ("instagram", "OTRO", "@alguien", "2026-12-27T10:00:00+00:00", "Me encanta"),
        ("instagram", "ABC123", "@otro", "2026-12-27T10:00:00+00:00", "Me encanta"),
        ("instagram", "ABC123", "@alguien", "2026-12-28T10:00:00+00:00", "Me encanta"),
        ("instagram", "ABC123", "@alguien", "2026-12-27T10:00:00+00:00", "Otro texto"),
    ],
)
def test_id_comentario_sintetico_cambia_con_cada_campo(cambio):
    original = ("instagram", "ABC123", "@alguien", "2026-12-27T10:00:00+00:00", "Me encanta")
    assert app.id_comentario_sintetico(*cambio) != app.id_comentario_sintetico(*original)


# --- T3: resultado por red, resumen y codigo de salida ----------------------------


def test_resultado_red_valores_por_defecto():
    res = app.ResultadoRed("youtube")
    assert res.red == "youtube"
    assert res.nuevas == 0
    assert res.actualizados == 0
    assert res.descartados == 0
    assert res.fallo is None


def test_resumen_tres_redes_ok():
    resultados = [
        app.ResultadoRed("youtube", nuevas=35, actualizados=4, descartados=2),
        app.ResultadoRed("x", nuevas=12),
        app.ResultadoRed("instagram", nuevas=8, actualizados=1),
    ]
    texto = app.formatear_resumen(resultados)
    assert "=== Resumen ===" in texto
    assert "YouTube" in texto and "X " in texto and "Instagram" in texto
    assert "nuevos: 35" in texto
    assert "TOTAL" in texto
    assert "nuevos: 55" in texto
    assert "actualizados: 5" in texto
    assert "descartados: 2" in texto
    assert "FALLO" not in texto
    assert "Código de salida: 0" in texto
    assert app.codigo_salida(resultados) == 0


def test_resumen_con_red_fallida_muestra_motivo_y_codigo_1():
    resultados = [
        app.ResultadoRed("youtube", nuevas=10),
        app.ResultadoRed("x", fallo="sesión no iniciada"),
        app.ResultadoRed("instagram", nuevas=3, actualizados=2, descartados=1),
    ]
    texto = app.formatear_resumen(resultados)
    assert "FALLO: sesión no iniciada" in texto
    assert "2 redes OK, 1 con fallo" in texto
    assert "Código de salida: 1" in texto
    assert app.codigo_salida(resultados) == 1


def test_codigo_salida_con_error_de_base():
    resultados = [app.ResultadoRed("youtube", nuevas=10)]
    assert app.codigo_salida(resultados, error_base=True) == 1


def test_resumen_todo_en_espanol():
    resultados = [app.ResultadoRed("youtube", nuevas=1, actualizados=1, descartados=1)]
    texto = app.formatear_resumen(resultados)
    for palabra in ("Resumen", "nuevos", "actualizados", "descartados", "OK", "Código de salida"):
        assert palabra in texto


# --- T5: nucleo de corrida y navegador --------------------------------------------


class _RelojFalso:
    def __init__(self, ahora=100.0):
        self.ahora = ahora
        self.dormidos = []

    def reloj(self):
        return self.ahora

    def dormir(self, segundos):
        self.dormidos.append(segundos)
        self.ahora += segundos

    def avanzar(self, segundos):
        self.ahora += segundos


def test_pausador_respeta_minimo_entre_peticiones():
    reloj = _RelojFalso()
    pausador = app.Pausador(2, reloj=reloj.reloj, dormir=reloj.dormir)
    pausador.esperar()
    assert reloj.dormidos == []
    pausador.esperar()
    assert reloj.dormidos == [2]
    pausador.esperar()
    assert reloj.dormidos == [2, 2]


def test_pausador_descuenta_el_tiempo_ya_transcurrido():
    reloj = _RelojFalso()
    pausador = app.Pausador(2, reloj=reloj.reloj, dormir=reloj.dormir)
    pausador.esperar()
    reloj.avanzar(1.5)
    pausador.esperar()
    assert reloj.dormidos == [pytest.approx(0.5)]


def test_pausador_no_espera_si_ya_paso_el_minimo():
    reloj = _RelojFalso()
    pausador = app.Pausador(2, reloj=reloj.reloj, dormir=reloj.dormir)
    pausador.esperar()
    reloj.avanzar(5)
    pausador.esperar()
    assert reloj.dormidos == []


def test_bloqueo_red_es_excepcion_con_motivo():
    error = app.BloqueoRed("sesión no iniciada")
    assert isinstance(error, Exception)
    assert str(error) == "sesión no iniciada"


def test_configuracion_de_las_tres_redes():
    assert app.REDES == ("youtube", "x", "instagram")
    assert app.CUENTAS_OFICIALES == {
        "youtube": {"yamahamotorcolombia"},
        "x": {"yamahacolombia"},
        "instagram": {"yamahacolombia"},
    }


# --- T6: extractor de YouTube (funciones puras) -----------------------------------


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("hace 2 días", HOY - timedelta(days=2)),
        ("hace 1 día (editado)", HOY - timedelta(days=1)),
        ("hace 1 día (editado)", HOY - timedelta(days=1)),
        ("hace 21 h", HOY - timedelta(hours=21)),
        ("hace 1 hora", HOY - timedelta(hours=1)),
        ("hace 11 horas", HOY - timedelta(hours=11)),
        ("hace 5 min", HOY - timedelta(minutes=5)),
        ("hace 20 minutos", HOY - timedelta(minutes=20)),
        ("hace 1 segundo", HOY - timedelta(seconds=1)),
        ("hace 2 sem.", HOY - timedelta(days=14)),
        ("hace 1 sem", HOY - timedelta(days=7)),
        ("hace 3 m", HOY - timedelta(days=90)),
        ("hace 1 mes", HOY - timedelta(days=30)),
        ("hace 2 meses", HOY - timedelta(days=60)),
        ("hace 1 a", HOY - timedelta(days=365)),
        ("hace 1 año", HOY - timedelta(days=365)),
        ("hace un momento", HOY),
        ("2 days ago", HOY - timedelta(days=2)),
        ("30 minutes ago", HOY - timedelta(minutes=30)),
    ],
)
def test_parsear_fecha_relativa_youtube(texto, esperado):
    assert app.parsear_fecha_relativa_youtube(texto, HOY) == esperado


@pytest.mark.parametrize("texto", ["", "   ", "hace mucho", "12 dic 2026", "ayer", None])
def test_parsear_fecha_relativa_youtube_no_reconocida(texto):
    assert app.parsear_fecha_relativa_youtube(texto, HOY) is None


def _datos_video_renderer():
    return {
        "videoRenderer": {
            "videoId": "abcDEF12345",
            "title": {"runs": [{"text": "Yamaha MT-07 2027"}]},
            "ownerText": {"runs": [{"text": "MotosMas"}]},
            "publishedTimeText": {"simpleText": "hace 3 días"},
            "viewCountText": {"simpleText": "39.569 vistas"},
        }
    }


def _datos_lockup():
    return {
        "richItemRenderer": {
            "content": {
                "lockupViewModel": {
                    "contentId": "wCJaH9kZ_fI",
                    "metadata": {
                        "lockupMetadataViewModel": {
                            "title": {"content": "Tecnología de la Yamaha XTZ 150 ABS"},
                            "metadata": {
                                "contentMetadataViewModel": {
                                    "metadataRows": [
                                        {
                                            "metadataParts": [
                                                {"text": {"content": "39\u00a0k"}},
                                                {"text": {"content": "hace 3 m"}},
                                            ]
                                        }
                                    ]
                                }
                            },
                        }
                    },
                }
            }
        }
    }


def _datos_short():
    return {
        "shortsLockupViewModel": {
            "entityId": "shorts-shelf-item-bEhe7y8w8AI",
            "overlayMetadata": {
                "primaryText": {"content": "Yamaha fan day"},
                "secondRow": {"metadataParts": [{"text": {"content": "2.3 K vistas"}}]},
            },
        }
    }


def _datos_post():
    return {
        "backstagePostRenderer": {
            "postId": "Ugx123",
            "contentText": {"runs": [{"text": "Nueva "}, {"text": "Yamaha MT-09"}]},
            "publishedTimeText": {"runs": [{"text": "hace 2 días"}]},
            "voteCount": {"simpleText": "1,2 mil"},
        }
    }


def test_yt_videos_de_respuesta_video_renderer():
    videos = app._yt_videos_de_respuesta(_datos_video_renderer())
    assert len(videos) == 1
    assert videos[0] == {
        "id": "abcDEF12345",
        "titulo": "Yamaha MT-07 2027",
        "canal": "MotosMas",
        "fecha_rel": "hace 3 días",
        "vistas": 39569,
    }


def test_yt_videos_de_respuesta_lockup_videos_de_canal():
    videos = app._yt_videos_de_respuesta(_datos_lockup())
    assert len(videos) == 1
    assert videos[0]["id"] == "wCJaH9kZ_fI"
    assert videos[0]["titulo"] == "Tecnología de la Yamaha XTZ 150 ABS"
    assert videos[0]["fecha_rel"] == "hace 3 m"
    assert videos[0]["vistas"] == 39000


def test_yt_videos_de_respuesta_ignora_ids_que_no_son_videos():
    datos = {
        "lockupViewModel": {
            "contentId": "PL1234567890abcdef",
            "metadata": {"lockupMetadataViewModel": {"title": {"content": "Lista"}}},
        }
    }
    assert app._yt_videos_de_respuesta(datos) == []


def test_yt_shorts_de_respuesta():
    shorts = app._yt_shorts_de_respuesta(_datos_short())
    assert shorts == [{"id": "bEhe7y8w8AI", "titulo": "Yamaha fan day", "vistas": 2300}]


def test_yt_posts_de_respuesta():
    posts = app._yt_posts_de_respuesta(_datos_post())
    assert posts == [
        {
            "id": "Ugx123",
            "texto": "Nueva Yamaha MT-09",
            "autor": None,
            "fecha_rel": "hace 2 días",
            "me_gusta": 1200,
        }
    ]


def test_yt_extraer_json_con_marca_ausente():
    assert app._yt_extraer_json("<html></html>", "var ytInitialData = ") is None
    assert app._yt_extraer_json(None, "var ytInitialData = ") is None


def _html_de_video():
    player = {
        "videoDetails": {
            "videoId": "q0al4fIGIGM",
            "title": "Las Motos de Antes eran mejor? Yamaha XTZ 125",
            "author": "Samuel Carvajal",
            "viewCount": "38995",
        },
        "microformat": {
            "playerMicroformatRenderer": {
                "uploadDate": "2026-12-26T15:19:04-08:00",
                "publishDate": "2026-12-26T15:19:04-08:00",
            }
        },
    }
    datos = {
        "contents": {
            "likeButtonViewModel": {"title": "1.4\u00a0K"},
            "contextualInfo": {"runs": [{"text": "142"}]},
        }
    }
    return (
        "<html><head><link rel=\"canonical\" href=\"https://www.youtube.com/watch?v=q0al4fIGIGM\">"
        "<script>var ytInitialPlayerResponse = " + json.dumps(player) + ";</script>"
        "<script>var ytInitialData = " + json.dumps(datos) + ";</script>"
        "<script>ytcfg.set({\"ownerProfileUrl\":\"http://www.youtube.com/@SamuelCarvajal\","
        "\"likeCount\":\"1480\"});</script></head></html>"
    )


def test_yt_metadatos_video():
    meta = app._yt_metadatos_video(_html_de_video())
    assert meta == {
        "id": "q0al4fIGIGM",
        "titulo": "Las Motos de Antes eran mejor? Yamaha XTZ 125",
        "autor": "@samuelcarvajal",
        "handle": "samuelcarvajal",
        "fecha": datetime(2026, 12, 26, 23, 19, 4),
        "vistas": 38995,
        "me_gusta": 1480,
        "comentarios": 142,
        "url": "https://www.youtube.com/watch?v=q0al4fIGIGM",
    }
    assert app.es_cuenta_oficial("youtube", meta["handle"]) is False


def test_yt_metadatos_video_de_cuenta_oficial():
    html = _html_de_video().replace("@SamuelCarvajal", "@YamahaMotorColombia")
    meta = app._yt_metadatos_video(html)
    assert meta["handle"] == "yamahamotorcolombia"
    assert app.es_cuenta_oficial("youtube", meta["handle"]) is True


def test_yt_metadatos_sin_player_devuelve_none():
    assert app._yt_metadatos_video("<html>No disponible</html>") is None


def test_yt_token_comentarios_y_orden_recientes():
    datos = {
        "contents": {
            "itemSectionRenderer": {
                "sectionIdentifier": "comment-item-section",
                "contents": [
                    {
                        "continuationItemRenderer": {
                            "continuationEndpoint": {
                                "continuationCommand": {"token": "TOK-COM"}
                            }
                        }
                    }
                ],
            }
        }
    }
    assert app._yt_token_comentarios(datos) == "TOK-COM"
    assert app._yt_token_comentarios({"contents": {}}) is None
    orden = {
        "sortFilterSubMenuRenderer": {
            "subMenuItems": [
                {
                    "title": "Principales",
                    "selected": True,
                    "serviceEndpoint": {"continuationCommand": {"token": "TOK-TOP"}},
                },
                {
                    "title": "Más recientes",
                    "selected": False,
                    "serviceEndpoint": {"continuationCommand": {"token": "TOK-NEW"}},
                },
            ]
        }
    }
    assert app._yt_token_orden_recientes(orden) == "TOK-NEW"
    assert app._yt_token_orden_recientes({"x": 1}) is None


def _respuesta_next_sintetica():
    return {
        "frameworkUpdates": {
            "entityBatchUpdate": {
                "mutations": [
                    {
                        "payload": {
                            "commentEntityPayload": {
                                "properties": {
                                    "commentId": "c1",
                                    "content": "Me encanta mi Yamaha",
                                    "publishedTime": "hace 2 horas",
                                    "replyLevel": 0,
                                },
                                "author": {"displayName": "@ana"},
                                "toolbar": {"likeCountA11y": "36 Me gusta", "likeCountNotliked": "35"},
                            }
                        }
                    },
                    {
                        "payload": {
                            "commentEntityPayload": {
                                "properties": {
                                    "commentId": "c1.r1",
                                    "content": {"content": "YAMAHA ES YAMAHA"},
                                    "publishedTime": "hace 1 día",
                                    "replyLevel": 1,
                                },
                                "author": {"displayName": "@luis"},
                                "toolbar": {"likeCountLiked": "2", "likeCountNotliked": "1",
                                            "likeCountA11y": "1 Me gusta"},
                            }
                        }
                    },
                ]
            }
        },
        "onResponseReceivedEndpoints": [
            {
                "appendContinuationItemsAction": {
                    "continuationItems": [
                        {
                            "commentThreadRenderer": {
                                "commentViewModel": {
                                    "commentViewModel": {"commentId": "c1"}
                                },
                                "replies": {
                                    "commentRepliesRenderer": {
                                        "contents": [
                                            {
                                                "continuationItemRenderer": {
                                                    "continuationEndpoint": {
                                                        "continuationCommand": {"token": "TOK-RESP"}
                                                    }
                                                }
                                            }
                                        ]
                                    }
                                },
                            }
                        },
                        {
                            "continuationItemRenderer": {
                                "continuationEndpoint": {
                                    "continuationCommand": {"token": "TOK-SIG"}
                                }
                            }
                        },
                    ]
                }
            }
        ],
    }


def test_yt_leer_pagina_comentarios():
    pagina = app._yt_leer_pagina_comentarios(_respuesta_next_sintetica())
    assert [c["id"] for c in pagina["comentarios"]] == ["c1", "c1.r1"]
    assert pagina["comentarios"][0] == {
        "id": "c1",
        "texto": "Me encanta mi Yamaha",
        "autor": "@ana",
        "fecha_rel": "hace 2 horas",
        "me_gusta": 36,
        "reply_level": 0,
    }
    assert pagina["comentarios"][1]["texto"] == "YAMAHA ES YAMAHA"
    assert pagina["comentarios"][1]["me_gusta"] == 1
    assert pagina["comentarios"][1]["reply_level"] == 1
    assert pagina["siguiente"] == "TOK-SIG"
    assert pagina["respuestas"] == [{"comentario_id": "c1", "token": "TOK-RESP"}]


@pytest.mark.parametrize(
    ("url", "texto", "esperado"),
    [
        ("https://www.youtube.com/results?search_query=yamaha", "Resultados normales", None),
        ("https://www.youtube.com/sorry/index?continue=x", "", "captcha"),
        (
            "https://www.youtube.com/results",
            "Our systems have detected unusual traffic from your computer network.",
            "captcha",
        ),
        ("https://consent.youtube.com/m?continue=x", "", "bloqueo de la red"),
    ],
)
def test_motivo_bloqueo_youtube(url, texto, esperado):
    assert app._motivo_bloqueo_youtube(url, texto) == esperado


def test_yt_debe_revisar_comentarios():
    ventana = app.calcular_ventana(HOY)
    # En ventana: siempre se revisan comentarios.
    assert app._yt_debe_revisar_comentarios(HOY - timedelta(days=2), ventana, HOY, False, False) is True
    # 8 a 30 dias: solo si es oficial o resultado de busqueda (RF-4, RF-22).
    hace_15 = HOY - timedelta(days=15)
    assert app._yt_debe_revisar_comentarios(hace_15, ventana, HOY, True, False) is True
    assert app._yt_debe_revisar_comentarios(hace_15, ventana, HOY, False, True) is True
    assert app._yt_debe_revisar_comentarios(hace_15, ventana, HOY, False, False) is False
    # Mas de 30 dias o sin fecha: no.
    assert app._yt_debe_revisar_comentarios(HOY - timedelta(days=40), ventana, HOY, True, True) is False
    assert app._yt_debe_revisar_comentarios(None, ventana, HOY, True, True) is False


def test_yt_registrar_comentario_reglas():
    ventana = app.calcular_ventana(HOY)
    meta = {"id": "q0al4fIGIGM", "url": "https://www.youtube.com/watch?v=q0al4fIGIGM"}
    recolectados = []
    registrar = recolectados.append
    base = {
        "id": "Ugw1", "texto": "Muy buen video", "autor": "@fan",
        "fecha_rel": "hace 2 horas", "me_gusta": 1, "reply_level": 0,
    }

    # Fuera de ventana: no se registra ni se descarta.
    app._yt_registrar_comentario(
        base, HOY - timedelta(days=9), meta, True, ventana, registrar
    )
    assert recolectados == []

    # Sin fecha: descartado (RF-14).
    app._yt_registrar_comentario(base, None, meta, True, ventana, registrar)
    assert recolectados.pop() is None

    # No oficial y sin mencionar Yamaha: no es registro.
    app._yt_registrar_comentario(base, HOY - timedelta(hours=2), meta, False, ventana, registrar)
    assert recolectados == []

    # Menciona Yamaha: comentario asociado a la publicacion.
    mencion = dict(base, id="Ugw2", texto="Yamaha por siempre", autor="@ana")
    app._yt_registrar_comentario(
        mencion, HOY - timedelta(hours=2), meta, False, ventana, registrar
    )
    registro = recolectados.pop()
    assert registro.pop("fecha_captura") is not None
    assert registro == {
        "red": "youtube",
        "tipo": "comentario",
        "id_contenido": "Ugw2",
        "id_publicacion": "q0al4fIGIGM",
        "url_publicacion": "https://www.youtube.com/watch?v=q0al4fIGIGM",
        "cuenta_oficial": False,
        "texto": "Yamaha por siempre",
        "autor": "@ana",
        "fecha_publicacion": HOY - timedelta(hours=2),
        "url": "https://www.youtube.com/watch?v=q0al4fIGIGM&lc=Ugw2",
        "idioma": "es",
        "me_gusta": 1,
        "comentarios": None,
        "compartidos": None,
        "vistas": None,
    }

    # Publicacion oficial: comentario sin mencionar Yamaha queda como oficial (RF-3).
    app._yt_registrar_comentario(base, HOY - timedelta(hours=2), meta, True, ventana, registrar)
    assert recolectados.pop()["cuenta_oficial"] is True

    # Autor oficial en publicacion de tercero: oficial.
    de_yamaha = dict(base, id="Ugw3", autor="@YamahaMotorColombia", texto="Gracias")
    app._yt_registrar_comentario(
        de_yamaha, HOY - timedelta(hours=2), meta, False, ventana, registrar
    )
    assert recolectados.pop()["cuenta_oficial"] is True


def test_yt_agregar_candidatos_deduplica_y_mezcla_origenes():
    candidatos = {}
    app._yt_agregar_de_datos(_datos_video_renderer(), "videos", "busqueda", candidatos)
    app._yt_agregar_de_datos(_datos_video_renderer(), "videos", "oficial", candidatos)
    assert list(candidatos) == ["abcDEF12345"]
    cand = candidatos["abcDEF12345"]
    assert cand["origenes"] == {"busqueda", "oficial"}
    assert cand["url"] == "https://www.youtube.com/watch?v=abcDEF12345"
    assert cand["tipo"] == "video"
    app._yt_agregar_de_datos(_datos_post(), "posts", "oficial", candidatos)
    assert candidatos["Ugx123"]["url"] == "https://www.youtube.com/post/Ugx123"
    assert candidatos["Ugx123"]["tipo"] == "post"
    app._yt_agregar_de_datos(_datos_short(), "shorts", "oficial", candidatos)
    assert candidatos["bEhe7y8w8AI"]["tipo"] == "short"


# --- T7: extractor de X (funciones puras) -----------------------------------------


def test_x_url_busqueda():
    url = app._x_url_busqueda(datetime(2026, 12, 20, 9, 0, 0))
    assert url.startswith("https://x.com/search?")
    assert "q=yamaha%20since%3A2026-12-20" in url
    assert "f=live" in url
    assert "src=typed_query" in url


@pytest.mark.parametrize(
    ("href", "esperado"),
    [
        ("/yamahacolombia/status/1234567890", ("yamahacolombia", "1234567890")),
        ("https://x.com/Samuel/status/42?s=20", ("samuel", "42")),
        ("https://twitter.com/alguien/status/99/photo/1", ("alguien", "99")),
        ("/yamahacolombia", None),
        ("/i/status/123", None),
        ("/home", None),
        ("", None),
        (None, None),
    ],
)
def test_x_partir_href(href, esperado):
    assert app._x_partir_href(href) == esperado


def _item_x(**cambios):
    item = {
        "href": "/yamahacolombia/status/1234567890",
        "datetime": "2026-12-27T15:30:00.000Z",
        "texto": "  La nueva Yamaha MT-09 🔥  ",
        "contexto": "",
        "metricas": {
            "respuestas": "12 respuestas. Haz clic para responder",
            "republicaciones": "1,2 mil republicaciones",
            "me_gusta": "3.456 me gusta",
            "vistas": "45 mil reproducciones",
        },
    }
    item.update(cambios)
    return item


def test_x_tweet_de_dom():
    tweet = app._x_tweet_de_dom(_item_x())
    assert tweet == {
        "id": "1234567890",
        "handle": "yamahacolombia",
        "autor": "@yamahacolombia",
        "texto": "La nueva Yamaha MT-09 🔥",
        "fecha": datetime(2026, 12, 27, 15, 30, 0),
        "url": "https://x.com/yamahacolombia/status/1234567890",
        "me_gusta": 3456,
        "comentarios": 12,
        "compartidos": 1200,
        "vistas": 45000,
        "es_repost": False,
    }


def test_x_tweet_sin_fecha():
    tweet = app._x_tweet_de_dom(_item_x(datetime="no-es-fecha"))
    assert tweet["id"] == "1234567890"
    assert tweet["fecha"] is None


def test_x_tweet_metricas_ausentes():
    tweet = app._x_tweet_de_dom(_item_x(metricas={}))
    assert tweet["me_gusta"] is None
    assert tweet["comentarios"] is None
    assert tweet["compartidos"] is None
    assert tweet["vistas"] is None


def test_x_tweet_href_invalido():
    assert app._x_tweet_de_dom(_item_x(href="/home")) is None


@pytest.mark.parametrize(
    ("contexto", "esperado"),
    [("Reenviado", True), ("Reposted by Yamaha", True), ("Fijado", False), ("", False)],
)
def test_x_tweet_repost(contexto, esperado):
    assert app._x_tweet_de_dom(_item_x(contexto=contexto))["es_repost"] is esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("25s", datetime(2026, 12, 29, 15, 59, 35)),
        ("8m", datetime(2026, 12, 29, 15, 52, 0)),
        ("2h", datetime(2026, 12, 29, 14, 0, 0)),
        ("Dec 28", datetime(2026, 12, 28, 12, 0, 0)),
        ("Dec 28, 2025", datetime(2025, 12, 28, 12, 0, 0)),
        ("28 dic", datetime(2026, 12, 28, 12, 0, 0)),
        ("Jan 3", datetime(2026, 1, 3, 12, 0, 0)),
        ("Mar 2", datetime(2026, 3, 2, 12, 0, 0)),
        ("texto raro", None),
        ("", None),
        (None, None),
    ],
)
def test_x_fecha_de_texto(texto, esperado):
    ahora = datetime(2026, 12, 29, 16, 0, 0)
    assert app._x_fecha_de_texto(texto, ahora) == esperado


def test_x_fecha_de_texto_futura_va_al_anio_anterior():
    ahora = datetime(2026, 1, 2, 9, 0, 0)
    assert app._x_fecha_de_texto("Dec 31", ahora) == datetime(2025, 12, 31, 12, 0, 0)


def test_x_tweet_fecha_desde_texto_sin_datetime():
    tweet = app._x_tweet_de_dom(_item_x(datetime=None, tiempo="Dec 28, 2026"))
    assert tweet["fecha"] == datetime(2026, 12, 28, 12, 0, 0)


def test_cookie_sesion():
    assert app._cookie_sesion([{"name": "auth_token", "value": "abc"}], "auth_token") is True
    assert app._cookie_sesion([{"name": "auth_token", "value": ""}], "auth_token") is False
    assert app._cookie_sesion([{"name": "sessionid", "value": "x"}], "auth_token") is False
    assert app._cookie_sesion([], "auth_token") is False
    assert app._cookie_sesion(None, "auth_token") is False


def test_x_registro_publicacion():
    tweet = app._x_tweet_de_dom(_item_x())
    registro = app._x_registro_publicacion(tweet, True)
    assert registro.pop("fecha_captura") is not None
    assert registro == {
        "red": "x",
        "tipo": "publicacion",
        "id_contenido": "1234567890",
        "id_publicacion": None,
        "url_publicacion": None,
        "cuenta_oficial": True,
        "texto": "La nueva Yamaha MT-09 🔥",
        "autor": "@yamahacolombia",
        "fecha_publicacion": datetime(2026, 12, 27, 15, 30, 0),
        "url": "https://x.com/yamahacolombia/status/1234567890",
        "idioma": "es",
        "me_gusta": 3456,
        "comentarios": 12,
        "compartidos": 1200,
        "vistas": 45000,
    }


def _respuesta_x(
    id_contenido="200", handle="fan", texto="Me encanta", fecha=HOY - timedelta(hours=2), **extra
):
    base = {
        "id": id_contenido,
        "handle": handle,
        "autor": "@" + handle,
        "texto": texto,
        "fecha": fecha,
        "url": f"https://x.com/{handle}/status/{id_contenido}",
        "me_gusta": 3,
        "comentarios": 1,
        "compartidos": 0,
        "vistas": 100,
        "es_repost": False,
    }
    base.update(extra)
    return base


def test_x_registrar_respuesta_reglas():
    raiz = {
        "id": "100",
        "handle": "yamahacolombia",
        "url": "https://x.com/yamahacolombia/status/100",
    }
    ventana = app.calcular_ventana(HOY)
    recolectados = []
    registrar = recolectados.append

    # Fuera de la ventana: ni se registra ni se descarta.
    app._x_registrar_respuesta(
        _respuesta_x(id_contenido="201", fecha=HOY - timedelta(days=9)),
        raiz,
        True,
        ventana,
        registrar,
    )
    assert recolectados == []

    # Sin fecha determinable: se descarta (RF-14).
    app._x_registrar_respuesta(
        _respuesta_x(fecha=None), raiz, False, ventana, registrar
    )
    assert recolectados.pop() is None

    # No oficial y sin mencionar Yamaha: no es registro.
    app._x_registrar_respuesta(
        _respuesta_x(id_contenido="202", texto="Muy bueno"), raiz, False, ventana, registrar
    )
    assert recolectados == []

    # Menciona Yamaha: se registra como comentario asociado a la raiz.
    app._x_registrar_respuesta(
        _respuesta_x(id_contenido="203", handle="ana", texto="La Yamaha va genial"),
        raiz,
        False,
        ventana,
        registrar,
    )
    registro = recolectados.pop()
    assert registro.pop("fecha_captura") is not None
    assert registro == {
        "red": "x",
        "tipo": "comentario",
        "id_contenido": "203",
        "id_publicacion": "100",
        "url_publicacion": "https://x.com/yamahacolombia/status/100",
        "cuenta_oficial": False,
        "texto": "La Yamaha va genial",
        "autor": "@ana",
        "fecha_publicacion": HOY - timedelta(hours=2),
        "url": "https://x.com/ana/status/203",
        "idioma": "es",
        "me_gusta": 3,
        "comentarios": 1,
        "compartidos": 0,
        "vistas": 100,
    }

    # Publicacion oficial: cualquier respuesta cuenta como oficial (RF-3).
    app._x_registrar_respuesta(
        _respuesta_x(id_contenido="204", handle="luis", texto="Que belleza"),
        raiz,
        True,
        ventana,
        registrar,
    )
    registro = recolectados.pop()
    assert registro["cuenta_oficial"] is True
    assert registro["id_publicacion"] == "100"

    # Autor oficial respondiendo en publicacion de tercero: cuenta como oficial.
    app._x_registrar_respuesta(
        _respuesta_x(id_contenido="205", handle="YamahaColombia", texto="Gracias"),
        raiz,
        False,
        ventana,
        registrar,
    )
    registro = recolectados.pop()
    assert registro["cuenta_oficial"] is True

    # Repost no es registro.
    app._x_registrar_respuesta(
        _respuesta_x(id_contenido="206", texto="Yamaha", es_repost=True),
        raiz,
        False,
        ventana,
        registrar,
    )
    assert recolectados == []


@pytest.mark.parametrize(
    ("url", "texto", "estado", "esperado"),
    [
        ("https://x.com/i/flow/login?redirect=x", "", 200, "sesión no iniciada"),
        ("https://x.com/login", "", 200, "sesión no iniciada"),
        ("https://x.com/account/access", "", 200, "captcha"),
        ("https://x.com/home", "Verify you are human", 200, "captcha"),
        ("https://x.com/home", "Rate limit exceeded", 429, "bloqueo de la red"),
        ("https://x.com/home", "", 429, "bloqueo de la red"),
        ("https://x.com/home", "", 403, "bloqueo de la red"),
        ("https://x.com/home", "Timeline normal", 200, None),
    ],
)
def test_x_motivo_bloqueo(url, texto, estado, esperado):
    assert app._x_motivo_bloqueo(url, texto, estado) == esperado


# --- T8: extractor de Instagram (funciones puras) ---------------------------------


def _epoch(fecha):
    from datetime import timezone

    return int(fecha.replace(tzinfo=timezone.utc).timestamp())


@pytest.mark.parametrize(
    ("href", "esperado"),
    [
        ("/yamahacolombia/reel/DhVfl6HhzQY/", "DhVfl6HhzQY"),
        ("/p/DhTqLvoNZj1/", "DhTqLvoNZj1"),
        ("https://www.instagram.com/reel/ABCdef_123-/?igsh=x", "ABCdef_123-"),
        ("https://www.instagram.com/yamahacolombia/tv/XYZ/", "XYZ"),
        ("/yamahacolombia/", None),
        ("/explore/tags/yamaha/", None),
        ("", None),
        (None, None),
    ],
)
def test_ig_shortcode_de_href(href, esperado):
    assert app._ig_shortcode_de_href(href) == esperado


def test_ig_fecha_epoch():
    assert app._ig_fecha_epoch(1798153924) == datetime(2026, 12, 24, 23, 12, 4)
    assert app._ig_fecha_epoch("1798125072") == datetime(2026, 12, 24, 15, 11, 12)
    assert app._ig_fecha_epoch(None) is None
    assert app._ig_fecha_epoch("") is None
    assert app._ig_fecha_epoch("abc") is None
    assert app._ig_fecha_epoch(True) is None


def _media_ig():
    return {
        "code": "DhVfl6HhzQY",
        "pk": "4059289583610180632",
        "taken_at": 1798125072,
        "like_count": 300,
        "comment_count": 2,
        "media_type": 2,
        "product_type": "clips",
        "user": {"username": "YamahaColombia", "is_verified": True},
        "caption": {"text": "Feliz Navidad de parte de la familia #YamahaColombia"},
    }


def _comentario_ig(pk="18141645739637089", usuario="wilmerpv", texto="Me encanta mi Yamaha", **extra):
    base = {
        "pk": pk,
        "created_at": _epoch(HOY - timedelta(hours=5)),
        "user": {"username": usuario},
        "text": texto,
        "comment_like_count": 4,
        "parent_comment_id": None,
    }
    base.update(extra)
    return base


def _scripts_ig(media=None, comentarios=()):
    comentarios = list(comentarios)
    anidado = {
        "require": [
            [
                "ScheduledServerJS",
                "handle",
                None,
                [
                    {
                        "__bbox": {
                            "result": {
                                "data": {
                                    "media_principal": media or _media_ig(),
                                    "xig_polaris_media": {
                                        "pk": (media or _media_ig())["pk"],
                                        "comments_connection": {
                                            "edges": [{"node": c} for c in comentarios],
                                            "page_info": {"has_next_page": False},
                                        },
                                    }
                                }
                            }
                        }
                    }
                ],
            ]
        ]
    }
    return [
        json.dumps({"require": [["otro", None]]}),
        json.dumps(anidado),
        json.dumps({"otro": {"taken_at": "no-es-media"}}),
        "no es json",
    ]


def test_ig_extraer_media_de_scripts():
    media = app._ig_extraer_media(_scripts_ig())
    assert media["code"] == "DhVfl6HhzQY"
    assert media["taken_at"] == 1798125072
    assert app._ig_extraer_media([]) is None
    assert app._ig_extraer_media(["{}", "no es json"]) is None
    assert app._ig_extraer_media(None) is None


def test_ig_publicacion_de_media():
    pub = app._ig_publicacion_de_media(_media_ig())
    assert pub == {
        "shortcode": "DhVfl6HhzQY",
        "handle": "yamahacolombia",
        "autor": "@YamahaColombia",
        "texto": "Feliz Navidad de parte de la familia #YamahaColombia",
        "fecha": datetime(2026, 12, 24, 15, 11, 12),
        "me_gusta": 300,
        "comentarios": 2,
        "vistas": None,
        "url": "https://www.instagram.com/p/DhVfl6HhzQY/",
    }


def test_ig_extraer_comentarios_de_scripts():
    scripts = _scripts_ig(
        comentarios=[
            _comentario_ig(),
            _comentario_ig(pk="185", usuario="jatorreslawyer", texto="", comment_like_count=0),
            _comentario_ig(),  # duplicado por pk
        ]
    )
    comentarios = app._ig_extraer_comentarios(scripts)
    assert [c["id"] for c in comentarios] == ["18141645739637089", "185"]
    assert comentarios[0] == {
        "id": "18141645739637089",
        "handle": "wilmerpv",
        "autor": "@wilmerpv",
        "texto": "Me encanta mi Yamaha",
        "fecha": HOY - timedelta(hours=5),
        "me_gusta": 4,
    }
    assert comentarios[1]["texto"] == ""
    assert comentarios[1]["me_gusta"] == 0


def test_ig_extraer_comentarios_sin_usuario():
    c = _comentario_ig(pk="99", usuario=None)
    c["user"] = None
    comentarios = app._ig_extraer_comentarios(_scripts_ig(comentarios=[c]))
    assert comentarios[0]["handle"] is None
    assert comentarios[0]["autor"] is None


def test_ig_agregar_enlaces_deduplica_y_mezcla_origenes():
    candidatos = {}
    hrefs = [
        "/yamahacolombia/reel/DhVfl6HhzQY/",
        "/yamahacolombia/reel/DhVfl6HhzQY/",
        "/yamahacolombia/",
        "/explore/tags/yamaha/",
    ]
    nuevos = app._ig_agregar_enlaces(hrefs, "cuenta", candidatos)
    assert len(nuevos) == 1
    assert list(candidatos) == ["DhVfl6HhzQY"]
    assert candidatos["DhVfl6HhzQY"]["url"] == "https://www.instagram.com/p/DhVfl6HhzQY/"
    assert candidatos["DhVfl6HhzQY"]["origenes"] == {"cuenta"}
    app._ig_agregar_enlaces(["/p/DhVfl6HhzQY/"], "hashtag", candidatos)
    assert candidatos["DhVfl6HhzQY"]["origenes"] == {"cuenta", "hashtag"}
    assert app._ig_agregar_enlaces([], "hashtag", candidatos) == []


def test_ig_registro_publicacion():
    pub = app._ig_publicacion_de_media(_media_ig())
    registro = app._ig_registro_publicacion(pub, True)
    assert registro.pop("fecha_captura") is not None
    assert registro == {
        "red": "instagram",
        "tipo": "publicacion",
        "id_contenido": "DhVfl6HhzQY",
        "id_publicacion": None,
        "url_publicacion": None,
        "cuenta_oficial": True,
        "texto": "Feliz Navidad de parte de la familia #YamahaColombia",
        "autor": "@YamahaColombia",
        "fecha_publicacion": datetime(2026, 12, 24, 15, 11, 12),
        "url": "https://www.instagram.com/p/DhVfl6HhzQY/",
        "idioma": "es",
        "me_gusta": 300,
        "comentarios": 2,
        "compartidos": None,
        "vistas": None,
    }


def _pub_ig():
    return app._ig_publicacion_de_media(_media_ig())


def test_ig_registrar_comentario_reglas():
    pub = _pub_ig()
    ventana = app.calcular_ventana(HOY)
    recolectados = []
    registrar = recolectados.append

    # Fuera de la ventana: ni se registra ni se descarta.
    fuera = {
        "id": "1", "handle": "fan", "autor": "@fan", "texto": "Yamaha",
        "fecha": HOY - timedelta(days=9), "me_gusta": 0,
    }
    app._ig_registrar_comentario(fuera, pub, True, ventana, registrar)
    assert recolectados == []

    # Sin fecha determinable: descartado (RF-14).
    sin_fecha = dict(fuera, id="2", fecha=None)
    app._ig_registrar_comentario(sin_fecha, pub, False, ventana, registrar)
    assert recolectados.pop() is None

    # No oficial y sin mencionar Yamaha: no es registro.
    neutro = {
        "id": "3", "handle": "fan", "autor": "@fan", "texto": "Muy bonita",
        "fecha": HOY - timedelta(hours=3), "me_gusta": 2,
    }
    app._ig_registrar_comentario(neutro, pub, False, ventana, registrar)
    assert recolectados == []

    # Menciona Yamaha: se registra asociado a la publicacion.
    mencion = dict(neutro, id="4", handle="ana", autor="@ana", texto="Quiero una Yamaha")
    app._ig_registrar_comentario(mencion, pub, False, ventana, registrar)
    registro = recolectados.pop()
    assert registro.pop("fecha_captura") is not None
    assert registro == {
        "red": "instagram",
        "tipo": "comentario",
        "id_contenido": "4",
        "id_publicacion": "DhVfl6HhzQY",
        "url_publicacion": "https://www.instagram.com/p/DhVfl6HhzQY/",
        "cuenta_oficial": False,
        "texto": "Quiero una Yamaha",
        "autor": "@ana",
        "fecha_publicacion": HOY - timedelta(hours=3),
        "url": "https://www.instagram.com/p/DhVfl6HhzQY/c/4/",
        "idioma": "es",
        "me_gusta": 2,
        "comentarios": None,
        "compartidos": None,
        "vistas": None,
    }

    # Publicacion oficial: comentario sin mencionar Yamaha queda como oficial (RF-3).
    app._ig_registrar_comentario(neutro, pub, True, ventana, registrar)
    registro = recolectados.pop()
    assert registro["cuenta_oficial"] is True
    assert registro["id_publicacion"] == "DhVfl6HhzQY"

    # Autor oficial en publicacion de tercero: oficial.
    de_yamaha = dict(neutro, id="5", handle="YamahaColombia", autor="@YamahaColombia")
    app._ig_registrar_comentario(de_yamaha, pub, False, ventana, registrar)
    assert recolectados.pop()["cuenta_oficial"] is True


def test_ig_comentario_sin_id_usa_sintetico_determinista():
    pub = _pub_ig()
    ventana = app.calcular_ventana(HOY)
    comentario = {
        "id": None, "handle": "ana", "autor": "@ana", "texto": "Yamaha por siempre",
        "fecha": HOY - timedelta(hours=1), "me_gusta": 0,
    }
    primera = []
    segunda = []
    app._ig_registrar_comentario(comentario, pub, False, ventana, primera.append)
    app._ig_registrar_comentario(comentario, pub, False, ventana, segunda.append)
    id_1 = primera[0]["id_contenido"]
    id_2 = segunda[0]["id_contenido"]
    assert id_1.startswith("sint-")
    assert id_1 == id_2
    assert primera[0]["url"] == "https://www.instagram.com/p/DhVfl6HhzQY/"

    otro = dict(comentario, texto="Yamaha distinto")
    tercera = []
    app._ig_registrar_comentario(otro, pub, False, ventana, tercera.append)
    assert tercera[0]["id_contenido"] != id_1


@pytest.mark.parametrize(
    ("url", "texto", "estado", "esperado"),
    [
        ("https://www.instagram.com/accounts/login/?next=/", "", 200, "sesión no iniciada"),
        ("https://www.instagram.com/challenge/", "", 200, "sesión no iniciada"),
        ("https://www.instagram.com/checkpoint/", "", 200, "sesión no iniciada"),
        ("https://www.instagram.com/p/abc/", "Confirma que eres humano", 200, "captcha"),
        ("https://www.instagram.com/p/abc/", "Please wait a few minutes before you try again.", 429, "bloqueo de la red"),
        ("https://www.instagram.com/p/abc/", "", 429, "bloqueo de la red"),
        ("https://www.instagram.com/p/abc/", "Comentarios", 200, None),
    ],
)
def test_ig_motivo_bloqueo(url, texto, estado, esperado):
    assert app._ig_motivo_bloqueo(url, texto, estado) == esperado
