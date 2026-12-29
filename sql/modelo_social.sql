SET NOCOUNT ON;
GO

IF SCHEMA_ID('social') IS NULL EXEC('CREATE SCHEMA social');
GO

IF OBJECT_ID('social.fact_mencion') IS NOT NULL DROP TABLE social.fact_mencion;
IF OBJECT_ID('social.dim_autor') IS NOT NULL DROP TABLE social.dim_autor;
IF OBJECT_ID('social.dim_fecha') IS NOT NULL DROP TABLE social.dim_fecha;
IF OBJECT_ID('social.dim_idioma') IS NOT NULL DROP TABLE social.dim_idioma;
IF OBJECT_ID('social.dim_tipo') IS NOT NULL DROP TABLE social.dim_tipo;
IF OBJECT_ID('social.dim_red') IS NOT NULL DROP TABLE social.dim_red;
GO

CREATE TABLE social.dim_red (
    red_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_social_dim_red PRIMARY KEY,
    red nvarchar(40) NOT NULL CONSTRAINT UQ_social_dim_red UNIQUE
);
CREATE TABLE social.dim_tipo (
    tipo_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_social_dim_tipo PRIMARY KEY,
    tipo nvarchar(30) NOT NULL CONSTRAINT UQ_social_dim_tipo UNIQUE
);
CREATE TABLE social.dim_idioma (
    idioma_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_social_dim_idioma PRIMARY KEY,
    idioma nvarchar(40) NOT NULL CONSTRAINT UQ_social_dim_idioma UNIQUE
);
CREATE TABLE social.dim_autor (
    autor_id int IDENTITY(1,1) NOT NULL CONSTRAINT PK_social_dim_autor PRIMARY KEY,
    red_id int NOT NULL CONSTRAINT FK_social_dim_autor_red REFERENCES social.dim_red(red_id),
    autor nvarchar(450) NOT NULL,
    CONSTRAINT UQ_social_dim_autor UNIQUE (red_id, autor)
);
CREATE TABLE social.dim_fecha (
    fecha date NOT NULL CONSTRAINT PK_social_dim_fecha PRIMARY KEY,
    anio smallint NOT NULL,
    mes tinyint NOT NULL,
    dia tinyint NOT NULL,
    semana_iso tinyint NOT NULL
);
CREATE TABLE social.fact_mencion (
    id_origen bigint NOT NULL CONSTRAINT PK_social_fact_mencion PRIMARY KEY,
    id_contenido nvarchar(400) NOT NULL,
    id_publicacion nvarchar(400) NULL,
    fecha date NOT NULL CONSTRAINT FK_social_fact_fecha REFERENCES social.dim_fecha(fecha),
    fecha_publicacion datetime2(6) NOT NULL,
    fecha_captura datetime2(6) NOT NULL,
    red_id int NOT NULL CONSTRAINT FK_social_fact_red REFERENCES social.dim_red(red_id),
    tipo_id int NOT NULL CONSTRAINT FK_social_fact_tipo REFERENCES social.dim_tipo(tipo_id),
    idioma_id int NOT NULL CONSTRAINT FK_social_fact_idioma REFERENCES social.dim_idioma(idioma_id),
    autor_id int NULL CONSTRAINT FK_social_fact_autor REFERENCES social.dim_autor(autor_id),
    cuenta_oficial bit NOT NULL,
    texto nvarchar(max) NOT NULL,
    url nvarchar(2000) NOT NULL,
    me_gusta int NULL,
    comentarios int NULL,
    compartidos int NULL,
    vistas bigint NULL
);
CREATE INDEX IX_social_fact_red_fecha ON social.fact_mencion (red_id, fecha);
GO

CREATE OR ALTER PROCEDURE social.cargar_modelo
AS
BEGIN
    SET NOCOUNT ON;
    BEGIN TRY
        BEGIN TRAN;

        DELETE FROM social.fact_mencion;
        DELETE FROM social.dim_autor;
        DELETE FROM social.dim_fecha;
        DELETE FROM social.dim_idioma;
        DELETE FROM social.dim_tipo;
        DELETE FROM social.dim_red;

        INSERT INTO social.dim_red (red)
        SELECT DISTINCT red FROM dbo.social_menciones_yamaha;

        INSERT INTO social.dim_tipo (tipo)
        SELECT DISTINCT tipo FROM dbo.social_menciones_yamaha;

        INSERT INTO social.dim_idioma (idioma)
        SELECT DISTINCT idioma FROM dbo.social_menciones_yamaha;

        INSERT INTO social.dim_autor (red_id, autor)
        SELECT DISTINCT r.red_id, s.autor
        FROM dbo.social_menciones_yamaha s
        JOIN social.dim_red r ON r.red = s.red
        WHERE s.autor IS NOT NULL;

        INSERT INTO social.dim_fecha (fecha, anio, mes, dia, semana_iso)
        SELECT DISTINCT
            CAST(s.fecha_publicacion AS date),
            YEAR(s.fecha_publicacion),
            MONTH(s.fecha_publicacion),
            DAY(s.fecha_publicacion),
            DATEPART(ISO_WEEK, s.fecha_publicacion)
        FROM dbo.social_menciones_yamaha s;

        INSERT INTO social.fact_mencion (
            id_origen, id_contenido, id_publicacion, fecha, fecha_publicacion, fecha_captura,
            red_id, tipo_id, idioma_id, autor_id, cuenta_oficial, texto, url,
            me_gusta, comentarios, compartidos, vistas
        )
        SELECT
            s.id, s.id_contenido, s.id_publicacion,
            CAST(s.fecha_publicacion AS date), s.fecha_publicacion, s.fecha_captura,
            r.red_id, t.tipo_id, i.idioma_id, a.autor_id, s.cuenta_oficial, s.texto, s.url,
            s.me_gusta, s.comentarios, s.compartidos, s.vistas
        FROM dbo.social_menciones_yamaha s
        JOIN social.dim_red r ON r.red = s.red
        JOIN social.dim_tipo t ON t.tipo = s.tipo
        JOIN social.dim_idioma i ON i.idioma = s.idioma
        LEFT JOIN social.dim_autor a ON a.red_id = r.red_id AND a.autor = s.autor;

        COMMIT;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        THROW;
    END CATCH
END;
GO

EXEC social.cargar_modelo;
GO

SELECT 'fact_mencion' AS tabla, COUNT(*) AS filas FROM social.fact_mencion
UNION ALL SELECT 'dim_red', COUNT(*) FROM social.dim_red
UNION ALL SELECT 'dim_tipo', COUNT(*) FROM social.dim_tipo
UNION ALL SELECT 'dim_idioma', COUNT(*) FROM social.dim_idioma
UNION ALL SELECT 'dim_autor', COUNT(*) FROM social.dim_autor
UNION ALL SELECT 'dim_fecha', COUNT(*) FROM social.dim_fecha
UNION ALL SELECT 'origen', COUNT(*) FROM dbo.social_menciones_yamaha;
GO
