# PyMon OOP Quest Multiusuario (POO en Python · Estilo RPG · SQLite + SSE + PyScript)

Versión multiusuario en red local orientada al aprendizaje de **Programación Orientada a Objetos (POO) en Python 3**, con interfaz colorida estilo Pokémon/RPG, animación celebratoria con **`python-mascot`** al subir de nivel o completar una **racha de 5 respuestas seguidas sin pistas**, evaluación real en navegador (**PyScript 2026.7.3** / Pyodide) y **ranking compartido en tiempo real** mediante **Node.js + `node:sqlite` + Server-Sent Events (SSE)**.

## Estructura y niveles de POO

- **3 niveles progresivos** (**20 retos por nivel**, **60 retos de POO en total**):
  1. **Entrenador Novato (Principiante POO):** `class`, `__init__`, `self`, valores por defecto, métodos de instancia, atributos de clase vs instancia, mutabilidad por instancia (`[]` en `__init__`), `__str__`, `isinstance`, interacción entre objetos y estado interno.
  2. **Líder de Gimnasio (Intermedio POO):** Encapsulación y *name mangling* (`__attr`), `@property` y `@setter`, `@classmethod` y `@staticmethod`, herencia y `super()`, sobreescritura, polimorfismo y *duck typing*, composición, `__len__`, `__contains__`, `__repr__`, `__eq__`, `__lt__`, `__add__` y excepciones personalizadas.
  3. **Campeón POO (Avanzado POO):** Clases abstractas (`abc.ABC` y `@abstractmethod`), mixins, herencia múltiple cooperativa y MRO C3, `@dataclass(frozen=True, order=True)` y `__post_init__`, `__slots__`, iteradores (`__iter__`/`__next__`), objetos invocables (`__call__`), descriptores (`__get__`/`__set__`/`__set_name__`), gestores de contexto (`__enter__`/`__exit__`), `__new__`/Singleton y patrones Factory, Strategy y Observer (SOLID/LSP).

## Reglas de puntuación y celebraciones

- Opción múltiple (6 retos por nivel): **+50 pts**
- Código Python POO real (14 retos por nivel): **+100 pts**
- Respuesta incorrecta: **−25 pts** (mínimo `0` en el nivel)
- Pista opcional: **−35 pts** (mínimo `0`, reinicia la racha sin pistas)
- **Meta por nivel:** **1000 puntos** (máximo total **3000 puntos**, con modo recuperación automático si se agotan los 20 retos sin llegar a la meta).
- **Temporizador de partida:** duración configurable basada en `DEFAULT_GAME_DURATION_MINUTES` (**30 minutos** por defecto; modificable con `$env:GAME_DURATION_MINUTES=45; node server.mjs`). Al llegar a `00:00`, el servidor guarda automáticamente el puntaje y la nota obtenida en SQLite y cierra la sesión del usuario.
- **Nota equivalente (escala chilena):** el ranking calcula y destaca bajo cada puntaje la nota equivalente (`1.0` a `7.0` mediante `calcular_nota_chile` al `60%` de exigencia con redondeo `ROUND_HALF_UP`). El puntaje máximo nominal (`MAX_TOTAL_SCORE`) es independiente del máximo del juego (`3000` pts) y toma por defecto **`2000` pts** (`4.0` en `1200` pts y `7.0` desde `2000` pts). Puedes ajustarlo al iniciar el servidor con `$env:GRADE_MAX_SCORE=2500; node server.mjs`.
- **Animaciones de `python-mascot`:** aparece sobre la pantalla celebrando cada **cambio de nivel** y cada **racha de 5 respuestas correctas seguidas sin usar pistas** (5, 10, 15...).

## Modo examen / seguridad

- **Editor de código protegido:** bloqueo total de copiar, cortar, pegar, arrastrar y menú contextual en `#code-input`.
- **Pantalla completa obligatoria:** exige pantalla completa al iniciar y bloquea/difumina la partida si el jugador sale de pantalla completa o cambia de pestaña/ventana (registrando `salidas_foco` en SQLite).
- **Base de datos protegida:** los jugadores no pueden reiniciar la BD desde la app (`DELETE /api/sessions` responde `403`). Para reiniciar manualmente, detén el servidor y elimina `data/python_oop_quest.sqlite`.
- **Recomendación presencial:** inicia el navegador en modo quiosco (`msedge --kiosk http://localhost:3002` o `chrome --kiosk http://localhost:3002`) para restringir atajos del sistema operativo.

## Cómo ejecutarlo

```bash
cd c:\Users\PATRICIO\Documents\proyectos\desarrollos\python-oop-quest-multiplayer
node server.mjs
```

Por defecto escucha en `http://localhost:3002` (configurable con `$env:PORT=3025; node server.mjs`).

## Endpoints del backend

| Método y ruta | Descripción |
| :--- | :--- |
| `GET /` | Sirve la aplicación web (`public/index.html`) |
| `GET /engine.py` | Sirve el motor Python POO y los 60 retos para PyScript |
| `GET /assets/*` | Sirve ilustraciones estáticas (`public/assets/`) |
| `GET /api/health` | Estado del servidor, versión de Node/SQLite y usuarios en línea |
| `GET /api/events` | Stream SSE con actualizaciones de ranking en tiempo real |
| `GET /api/ranking` | Top 30 jugadores por mejor puntaje histórico |
| `GET /api/history` | Últimas 100 sesiones registradas en SQLite |
| `POST /api/sessions` | Crea una nueva sesión de jugador |
| `PATCH /api/sessions/:id` | Actualiza puntaje (hasta 1000 por nivel / 3000 total), nivel, alertas y métricas |
| `GET /api/export.sqlite` | Descarga el archivo SQLite real (`python_oop_quest_compartido.sqlite`) |
| `DELETE /api/sessions` | Deshabilitado (`403`): los jugadores no pueden reiniciar la base de datos |
