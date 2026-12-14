---
name: qa-test-auditor
description: Auditoría de calidad de pruebas y TDD guiado por contratos en IncidentOps (Semana 5, ISIA). Úsalo al escribir o revisar suites de pruebas: derivar casos borde en fase RED desde la especificación antes de implementar, auditar señales de prueba engañosa (reward hacking: aserciones vacías, mocks que sustituyen la lógica bajo prueba, casos límite ausentes, pruebas que sobreviven a condiciones invertidas) y exigir cobertura real de src/domain/ y src/application/ con --cov-fail-under=80 sin inflar la suite.
---

# Auditoría de calidad de pruebas en IncidentOps

Este skill guía a un agente de IA en la escritura y revisión de suites de pruebas. El objetivo no
es que la suite pase ni que el porcentaje de cobertura suba: es que las pruebas **validen los
contratos** del sistema y resistan el reward hacking (pruebas que "puntúan bien" en métricas
automáticas sin verificar comportamiento real).

## 1. TDD guiado por contratos: casos borde primero

- Antes de tocar la implementación, deriva de la especificación/contrato los **casos borde** y
  escríbelos como pruebas en fase **RED** (fallan porque el comportamiento aún no existe).
- Cada caso borde debe citar la cláusula del contrato que lo justifica: una prueba sin contrato
  de origen es una opinión, no una especificación ejecutable.
- Recorre explícitamente las fronteras del contrato: valores vacíos, límites exactos (por ejemplo
  `raw_text` de 1 y 8,000 caracteres), entradas inválidas, vocabularios cerrados y transiciones
  de estado.
- Solo después de tener la suite RED escribe la implementación hasta llegar a GREEN. Prohibido
  escribir implementación primero y "decorarla" con pruebas posteriores.

## 2. Auditoría de prueba engañosa (reward hacking)

Audita la suite generada contra estas cuatro señales. Una sola señal presente invalida la prueba
afectada hasta que se corrija:

1. **Aserciones vacías o triviales**: `assert res is not None`, `assert result` o capturar la
   respuesta sin verificar ningún campo. Toda prueba debe afirmar contenido observable: valores
   de retorno, estado persistido o excepciones específicas.
2. **Mocks que reemplazan la lógica bajo prueba**: si el doble de prueba sustituye precisamente
   el comportamiento que la prueba dice validar, la prueba valida el mock, no el sistema.
   Los mocks son para dependencias externas (reloj, red, almacén), nunca para la unidad misma.
3. **Ausencia de casos límite/inválidos**: una suite que solo cubre el camino feliz no es una
   suite. Verifica que existan pruebas para entradas inválidas, fronteras del contrato y
   condiciones de error, no solo para el caso nominal.
4. **Pruebas que sobreviven a la inversión de una condición de negocio**: muta manualmente una
   condición central (por ejemplo, `>=` por `>`, o negar un `if` de negocio) y confirma que al
   menos una prueba falla. Si la suite sigue en verde tras la mutación, la condición no está
   realmente probada.

## 3. Cobertura real, no inflada

- Exige cobertura sobre `src/domain/` y `src/application/` con
  `--cov-fail-under=80` (pytest-cov). El umbral es un piso mínimo, no la meta.
- **Prohibido inflar la suite** con pruebas duplicadas, parametrizaciones triviales o pruebas
  que solo ejecutan código para subir el porcentaje: cada prueba debe aportar una afirmación
  nueva sobre el contrato.
- La cobertura mide qué líneas se **ejecutaron**, no qué se **validó**. Por eso los porcentajes
  por sí solos no detectan pruebas engañosas: la auditoría de la sección 2 es obligatoria y no
  sustituible por la métrica.

## 4. Por qué la cobertura sola no garantiza calidad

Una prueba con aserción vacía ejecuta el código bajo prueba —y suma a la cobertura— pero no
valida nada: reporta 100% en las líneas que recorre y 0% de confianza en su comportamiento.
La métrica de cobertura es necesaria (detecta código nunca ejecutado) pero insuficiente: solo
la combinación de casos borde derivados del contrato, aserciones sustantivas y resistencia a
mutaciones demuestra que la suite protege el comportamiento.

## 5. Estilo

- Prosa, docstrings y mensajes en español; identificadores técnicos en inglés
  (`--cov-fail-under`, `raw_text`, `ValidationError`).
- Líneas de menos de ~100 caracteres. Sin espacios finales.

## Referencias

- pytest-cov: https://pytest-cov.readthedocs.io/
- GitHub Actions: https://docs.github.com/actions
