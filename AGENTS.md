# AGENTS.md

Instrucciones para cualquier asistente de código (Claude Code u otro) que trabaje en este repositorio.

## Proyecto

Trabajo final del curso **Tópicos en Ciencias de la Computación** (UPC): **Alternativa 3, Gobernanza Descentralizada de Microrredes Energéticas y Movilidad (Smart Grid M2M)**.

Es un sistema multiagente abierto y descentralizado en Python. Generadores, baterías, estaciones de carga y flotas de vehículos eléctricos negocian energía mediante subastas (FIPA-Contract-Net) y toman decisiones secuenciales con MDP/POMDP. Incluye visualización en tiempo real con PyGame.

Documentos de referencia (leer antes de proponer cambios grandes):

- `Enunciado_Trabajo_Final.pdf`: requisitos oficiales y rúbrica.
- `CONSIDERACIONES_CURSO.md`: conceptos del curso, funcionalidades de los demos del profesor y la arquitectura propuesta.

## Reglas de Git (OBLIGATORIAS)

1. **No ejecutes `git commit`, `git push`, `git merge`, `git rebase` ni `git reset`.** Nunca.
2. **Propón los commits.** Cuando un cambio tenga sentido como unidad, detente y muestra:
   - la lista de archivos a incluir (para `git add`);
   - el mensaje de commit propuesto, en formato *Conventional Commits* en español, por ejemplo `feat(bateria): política MDP con value iteration`.

   El equipo revisa y hace el commit manualmente.
3. **Trabajo por ramas:**
   - `main`: rama estable. **Nunca se trabaja directamente sobre `main`.**
   - `feature/<nombre-corto>`: una rama por funcionalidad, creada desde `main`, por ejemplo `feature/subasta-contract-net`, `feature/bateria-mdp`, `feature/visual-2d` o `feature/experimentos`.
   - Correcciones: `fix/<nombre-corto>`.
4. Antes de empezar una tarea, revisa la rama actual con `git status` / `git branch`. Si estás en `main`, **propón** el nombre de la rama feature y el comando `git switch -c feature/...`, y espera confirmación. Crear una rama local sí está permitido cuando el usuario lo confirme.
5. Al terminar una feature, **propón** cómo integrarla a `main` (merge o PR), pero no la ejecutes.
6. Nunca incluyas en un commit propuesto archivos generados o pesados: `results/` con datos masivos, `__pycache__/`, `.venv/`, `*.pyc` o binarios. Mantén `.gitignore` al día.

## Convenciones de código

- **Python ≥ 3.10.** Usa *type hints* y docstrings breves.
- **Idioma:** nombres de dominio, comentarios y logs **en español** (consistente con los demos del profesor: `estado`, `salida`, `persona`). Términos técnicos estándar (`step`, `setup`, `Behaviour`, `Performative`) en inglés.
- **Comentarios puntuales:** explicar el *por qué*, sobre todo donde aparece un concepto del curso (Bellman, actualización bayesiana, Contract-Net, γ). El equipo debe poder defender cada parte en la sustentación oral.
- **Framework de agentes:** reutilizar el estilo JADE de los demos del profesor (`acl.py`, `behaviours.py`: `BaseAgent`, `CyclicBehaviour`, `TickerBehaviour`, `ParallelBehaviour`, `DFService`, `ACLMessage`). Extenderlo, no reemplazarlo, salvo que se acuerde.
- **Descentralización:** ningún agente lee ni modifica el estado interno de otro. La coordinación entre agentes se hace **por mensajes ACL**. El entorno (clima, demanda, red) puede ser consultado como percepción, con ruido cuando corresponda. El `MonitorAgent`, si existe, solo observa y mide: nunca decide.
- **Separación simulación / render:** la simulación debe poder correr **sin PyGame** (modo headless) para los experimentos. El render solo lee el estado.
- **Reproducibilidad:** toda aleatoriedad pasa por un generador con semilla configurable (`numpy.random.default_rng(seed)`). Nada de `random` global sin semilla.
- **Configuración:** los parámetros (número de agentes, γ, ruido, capacidades, tarifas) van en `config/`, no en *magic numbers* dispersos.
- **Dependencias:** NumPy, PyGame, Matplotlib, Pandas y SciPy son las base. No agregues librerías nuevas sin proponerlo primero y explicar por qué.

## Entorno virtual y dependencias (OBLIGATORIO)

- Se trabaja **siempre dentro de un entorno virtual** `.venv/` en la raíz del repo. **Nunca** instales paquetes en el Python global del sistema.
  - Crear: `python -m venv .venv`
  - Activar en Windows (PowerShell): `.venv\Scripts\Activate.ps1`
  - Activar en Linux/macOS: `source .venv/bin/activate`
  - Instalar: `pip install -r requirements.txt`
- **Todas** las dependencias del proyecto, incluidas las de desarrollo y tests (por ejemplo `pytest`), van en **un solo `requirements.txt`**, con versión mínima o fijada (`numpy>=1.26`, `pygame>=2.6`).
- Si una tarea necesita una librería nueva: primero **propónla** (nombre, para qué y alternativa sin ella). Cuando se apruebe, agrégala a `requirements.txt` **en el mismo cambio** donde se usa.
- Todos los comandos que indiques (tests, demo, experimentos) deben suponer el `.venv` activado, o usar su intérprete directamente (`.venv/Scripts/python` o `.venv/bin/python`).
- `.venv/` debe estar en `.gitignore`.
- El README debe explicar la creación del entorno y la instalación paso a paso, para Windows y Linux/macOS.

## Verificación antes de proponer un commit

1. `pytest` pasa (crear tests para la lógica nueva: Bellman, creencias, subastas, balance de energía).
2. La simulación corre **sin pantalla** al menos un episodio corto sin errores, por ejemplo `python -m experiments.run_experiments --episodios 2 --headless`.
3. Si se tocó la parte visual, la demo arranca. Con `SDL_VIDEODRIVER=dummy` se puede verificar sin ventana.
4. Indica en tu resumen **qué probaste y qué no**.

## Forma de trabajo

- Trabaja **por etapas pequeñas** y revisables (una feature por rama).
- Antes de cambios grandes o de arquitectura, **presenta un plan corto y espera confirmación**.
- Si algo del enunciado es ambiguo, pregunta o deja la decisión documentada en `docs/decisiones.md`.
- Mantén actualizado `README.md` (instalación, ejecución de la demo, ejecución de experimentos, controles del teclado).
- No borres archivos del equipo sin confirmación.