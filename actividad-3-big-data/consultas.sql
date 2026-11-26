-- Resultados de negocio de la corrida más reciente de un millón de filas.
SELECT zona, hora_utc, registros, round(temp_media::numeric,2) AS temperatura_media, alertas
FROM resumen_horario
WHERE corrida = (SELECT max(corrida) FROM resumen_horario WHERE corrida LIKE 'n1000000-r3-%')
ORDER BY alertas DESC, zona, hora_utc LIMIT 10;

SELECT sensor, zona, registros, alertas, temp_maxima
FROM ranking_sensores
WHERE corrida = (SELECT max(corrida) FROM ranking_sensores WHERE corrida LIKE 'n1000000-r3-%')
ORDER BY alertas DESC, sensor LIMIT 10;
