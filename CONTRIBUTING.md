# Contribuir

> El proyecto está finalizado y el repositorio, archivado: no acepta issues ni pull requests. Puedes hacer un fork bajo la licencia MIT; estas son las normas que siguió el desarrollo.

1. Instala el proyecto en modo editable con las dependencias de desarrollo:

   ```bash
   python -m pip install -e ".[dev]"
   ```

2. Ejecuta los tests:

   ```bash
   python -m pytest tests
   ```

   Hay que pasar la ruta `tests` a propósito: el `pyproject.toml` no define configuración de pytest.

3. Normas:
   - sin dependencias de runtime nuevas salvo que no haya alternativa razonable;
   - toda funcionalidad nueva viene con tests, y los tests usan `ScriptedLLM` (no llaman a modelos reales);
   - las integraciones opcionales (Graphify, RTK, GSD, ECC) no pueden romper el núcleo si no están instaladas;
   - los proveedores nuevos se registran en `ProviderFactory`; los agentes no se tocan;
   - documenta en `ARCHITECTURE.md` cualquier decisión de arquitectura discutible.
4. Nunca subas `.env` ni secretos.
