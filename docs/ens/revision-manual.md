# Revisión manual de una muestra del catálogo ENS

El verificador automático compara el catálogo con el XML del BOE, pero quien lo ha escrito podría haber leído mal el
texto de la misma forma que el generador. Esta revisión la hace una persona contra la versión oficial publicada.

- Catálogo revisado: versión 1.0.0 (XML del BOE con SHA-256 `3ba79c1edcfcff38…`).
- Texto oficial: https://www.boe.es/buscar/act.php?id=BOE-A-2022-7191 (Anexo II).
- Cómo revisar: busca cada medida por su código en el BOE, copia la referencia del texto, compara y firma.

Las columnas «Texto BOE (referencia)», «¿Coincide?», «Revisado por» y «Fecha» se rellenan a mano.

| Medida | Motivo de la selección | Texto BOE (referencia) | Valor en catálogo | ¿Coincide? | Revisado por | Fecha |
|---|---|---|---|---|---|---|
| `org.1` | Marco organizativo; se exige por categoría |  | Política de seguridad<br>Categoría<br>BÁSICA: aplica; MEDIA: aplica; ALTA: aplica<br>Requisitos base: 5<br>Refuerzos definidos: ninguno |  |  |  |
| `org.4` | Marco organizativo; proceso de autorización |  | Proceso de autorización<br>Categoría<br>BÁSICA: aplica; MEDIA: aplica; ALTA: aplica<br>Requisitos base: 8<br>Refuerzos definidos: ninguno |  |  |  |
| `op.pl.5` | Marco operacional; depende de la categoría y es «n.a.» en alguna |  | Componentes certificados<br>Categoría<br>BÁSICA: n.a.; MEDIA: aplica; ALTA: aplica<br>Requisitos base: 2<br>Refuerzos definidos: R1, R2 |  |  |  |
| `op.acc.5` | Control de acceso; refuerzos a elegir entre varios |  | Mecanismo de autenticación (usuarios externos)<br>Dimensiones C I T A<br>BAJO: + [R1 o R2 o R3 o R4]; MEDIO: + [R2 o R3 o R4] + R5; ALTO: + [R2 o R3 o R4] + R5<br>Requisitos base: 9<br>Refuerzos definidos: R1, R2, R3, R4, R5, R6, R7 |  |  |  |
| `op.exp.4` | Explotación; se exige por categoría y tiene refuerzos |  | Mantenimiento y actualizaciones de seguridad<br>Categoría<br>BÁSICA: aplica; MEDIA: + R1; ALTA: + R1 + R2<br>Requisitos base: 3<br>Refuerzos definidos: R1, R2, R3, R4 |  |  |  |
| `op.exp.8` | Explotación; depende de una dimensión y tiene refuerzos |  | Registro de la actividad<br>Dimensiones T<br>BAJO: aplica; MEDIO: + R1 + R2 + R3 + R4; ALTO: + R1 + R2 + R3 + R4 + R5<br>Requisitos base: 2<br>Refuerzos definidos: R1, R2, R3, R4, R5 |  |  |  |
| `op.cont.2` | Depende de la disponibilidad; «n.a.» en los niveles inferiores |  | Plan de continuidad<br>Dimensiones D<br>BAJO: n.a.; MEDIO: n.a.; ALTO: aplica<br>Requisitos base: 5<br>Refuerzos definidos: R1, R2 |  |  |  |
| `mp.info.3` | Protección de la información; depende de varias dimensiones |  | Firma electrónica<br>Dimensiones I A<br>BAJO: aplica; MEDIO: + R1 + R2 + R3; ALTO: + R1 + R2 + R3 + R4<br>Requisitos base: 1<br>Refuerzos definidos: R1, R2, R3, R4, R5 |  |  |  |
| `mp.info.6` | Protección de la información; aquí el verificador encontró un defecto ya corregido |  | Copias de seguridad<br>Dimensiones D<br>BAJO: aplica; MEDIO: + R1; ALTO: + R1 + R2<br>Requisitos base: 2<br>Refuerzos definidos: R1, R2 |  |  |  |
| `mp.com.3` | Protección de las comunicaciones; depende de dimensiones y tiene refuerzos |  | Protección de la integridad y de la autenticidad<br>Dimensiones I A<br>BAJO: aplica; MEDIO: + R1 + R2; ALTO: + R1 + R2 + R3 + R4<br>Requisitos base: 3<br>Refuerzos definidos: R1, R2, R3, R4, R5 |  |  |  |
