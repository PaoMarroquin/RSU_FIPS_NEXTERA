"""
Serializers del modulo de proyectos RSU.

Traducen el proyecto y todas sus tablas de detalle a JSON, y concentran las
validaciones de negocio del ANEXO 4.

ProyectoRSUSerializer es anidado y escribible: en una sola peticion se crean
o actualizan el proyecto, sus asignaturas, docentes, actividades, cronograma,
documentos, metas y sub-items de eje. Eso evita que el frontend tenga que
orquestar varias llamadas para guardar un formulario.

Validaciones que aplica:
- La escuela y el departamento deben pertenecer a la facultad elegida.
- Si se marca "otro" como beneficiario, hay que detallarlo.
- Si el eje RSU es "Otros", hay que describirlo.
- tipo_actividad solo admite los valores de TIPOS_ACTIVIDAD_VALIDOS.
- Un proyecto solo se puede editar en estado borrador u observado.
- El valor meta de un indicador debe superar su linea base.
- Una evidencia lleva archivo o enlace, nunca ambos.

Conecta con:
- apps/proyectos/models.py: modelos que serializa.
- apps/proyectos/views.py: vistas que los usan.
- apps/planificacion/models.py: catalogos referenciados por el proyecto.
"""
from datetime import date
from rest_framework import serializers
from django.db import transaction
from django.db.models import Sum, F
from .models import (
    ProyectoRSU, ProyectoAsignatura, ProyectoDocente,
    ActividadProyecto, CronogramaAccion,
    DocumentoSustentoProyecto, PartidaPresupuestaria, MetaIndicadorProyecto,
    FuenteFinanciamiento, TipoBeneficiario, ProyectoEjeSubitem,
    RevisionProyecto, Notificacion, HistorialEstadoProyecto,
    AvanceActividad, EvidenciaAvance, InformeFinalizacion,
)
from apps.planificacion.models import ODS, EjeRSU, EjeRSUSubitem, LineaEstrategica, ObjetivoInstitucional, PeriodoAcademico
from apps.usuarios.models import Facultad, EscuelaProfesional, DepartamentoAcademico


# ──────────────────────────────────────────────────────────────────────────────
# Nested serializers
# ──────────────────────────────────────────────────────────────────────────────

class ProyectoAsignaturaSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProyectoAsignatura
        fields = ['id', 'nombre_asignatura', 'codigo_asignatura', 'anio_carrera', 'semestre']


class ProyectoDocenteSerializer(serializers.ModelSerializer):
    docente_nombre    = serializers.CharField(source='docente.nombres', read_only=True)
    docente_apellidos = serializers.CharField(source='docente.apellidos', read_only=True)
    docente_correo    = serializers.CharField(source='docente.correo_institucional', read_only=True)
    docente_firma     = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = ProyectoDocente
        fields = [
            'id', 'docente',
            'docente_nombre', 'docente_apellidos', 'docente_correo', 'docente_firma',
            'rol_en_proyecto',
        ]

    def get_docente_firma(self, obj):
        request = self.context.get('request')
        if obj.docente.firma_digital and request:
            return request.build_absolute_uri(obj.docente.firma_digital.url)
        return None


class CronogramaAccionSerializer(serializers.ModelSerializer):
    class Meta:
        model = CronogramaAccion
        fields = [
            'id', 'actividad', 'descripcion', 'fecha_inicio', 'fecha_fin',
            'responsable', 'evidencia_esperada', 'estado_avance', 'orden',
        ]
        extra_kwargs = {'actividad': {'required': True, 'allow_null': False}}

    def validate(self, attrs):
        inicio = attrs.get('fecha_inicio', getattr(self.instance, 'fecha_inicio', None))
        fin = attrs.get('fecha_fin', getattr(self.instance, 'fecha_fin', None))
        if inicio and fin and fin < inicio:
            raise serializers.ValidationError(
                {'fecha_fin': 'La fecha de fin no puede ser anterior a la fecha de inicio.'})
        return attrs


class AccionAnidadaSerializer(CronogramaAccionSerializer):
    """Acción dentro del bloque de su actividad: la actividad la pone el padre."""
    class Meta(CronogramaAccionSerializer.Meta):
        fields = [f for f in CronogramaAccionSerializer.Meta.fields if f != 'actividad']
        extra_kwargs = {}


class ActividadProyectoSerializer(serializers.ModelSerializer):
    """
    VI. Actividad: solo nombre y descripción. El responsable, las fechas y la
    evidencia esperada se registran en las acciones de su bloque del
    cronograma (`acciones`).

    `estado` es de solo lectura: la actividad se completa al registrar un
    avance con evidencia, que además recalcula el % de ejecución del proyecto.
    """
    acciones = AccionAnidadaSerializer(many=True, required=False)

    class Meta:
        model = ActividadProyecto
        fields = ['id', 'nombre', 'descripcion', 'curso_vinculado', 'estado', 'orden', 'acciones']
        read_only_fields = ['estado']

    def _guardar_acciones(self, actividad, acciones):
        for i, accion in enumerate(acciones, start=1):
            accion.setdefault('orden', i)
            CronogramaAccion.objects.create(
                proyecto=actividad.proyecto, actividad=actividad, **accion)

    def create(self, validated_data):
        acciones = validated_data.pop('acciones', [])
        with transaction.atomic():
            actividad = ActividadProyecto.objects.create(**validated_data)
            self._guardar_acciones(actividad, acciones)
        return actividad

    def update(self, instance, validated_data):
        acciones = validated_data.pop('acciones', None)
        with transaction.atomic():
            instance = super().update(instance, validated_data)
            if acciones is not None:
                instance.acciones.all().delete()
                self._guardar_acciones(instance, acciones)
        return instance


class DocumentoSustentoProyectoSerializer(serializers.ModelSerializer):
    class Meta:
        model = DocumentoSustentoProyecto
        fields = ['id', 'archivo', 'nombre', 'uploaded_at']


class PartidaPresupuestariaSerializer(serializers.ModelSerializer):
    monto_presupuestado = serializers.SerializerMethodField(read_only=True)
    categoria_display = serializers.CharField(source='get_categoria_display', read_only=True)
    tipo_recurso_display = serializers.CharField(source='get_tipo_recurso_display', read_only=True)

    class Meta:
        model = PartidaPresupuestaria
        fields = [
            'id', 'categoria', 'categoria_display',
            'tipo_recurso', 'tipo_recurso_display',
            'descripcion', 'unidad', 'cantidad',
            'costo_unitario', 'monto_presupuestado', 'monto_ejecutado',
            'fuente', 'orden',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['created_at', 'updated_at']

    def get_monto_presupuestado(self, obj):
        return obj.monto_presupuestado

    def validate_cantidad(self, value):
        if value < 1:
            raise serializers.ValidationError({'cantidad': 'La cantidad debe ser al menos 1.'})
        return value

    def validate_costo_unitario(self, value):
        if value < 0:
            raise serializers.ValidationError({'costo_unitario': 'El costo unitario no puede ser negativo.'})
        return value

    def validate_monto_ejecutado(self, value):
        if value < 0:
            raise serializers.ValidationError('El monto ejecutado no puede ser negativo.')
        return value

    def validate(self, attrs):
        categoria = attrs.get('categoria', getattr(self.instance, 'categoria', ''))
        descripcion = attrs.get('descripcion', getattr(self.instance, 'descripcion', ''))
        if categoria == 'otros' and not str(descripcion).strip():
            raise serializers.ValidationError({
                'descripcion': 'La descripción es obligatoria cuando la categoría es "Otros".'
            })
        return attrs

class FuenteFinanciamientoSerializer(serializers.ModelSerializer):
    fuente_display = serializers.CharField(source='get_fuente_display', read_only=True)
    partidas = PartidaPresupuestariaSerializer(many=True, read_only=True)

    class Meta:
        model = FuenteFinanciamiento
        fields = ['id', 'fuente', 'fuente_display', 'monto', 'descripcion', 'partidas', 'created_at', 'updated_at']
        read_only_fields = ['created_at', 'updated_at']

    def validate_monto(self, value):
        if value < 0:
            raise serializers.ValidationError('El monto no puede ser negativo.')
        return value


class TipoBeneficiarioSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoBeneficiario
        fields = ['id', 'codigo', 'label', 'orden']


class MetaIndicadorProyectoSerializer(serializers.ModelSerializer):
    porcentaje_avance = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = MetaIndicadorProyecto
        fields = [
            'id', 'meta_descripcion', 'indicador_nombre', 'unidad_medida',
            'linea_base', 'valor_meta', 'valor_alcanzado',
            'porcentaje_avance',
            'metodo_verificacion', 'fuente_verificacion', 'orden',
        ]
        read_only_fields = ['id']

    def get_porcentaje_avance(self, obj):
        """Calcula el avance respecto a la meta. Retorna None si no hay datos suficientes."""
        if obj.valor_meta is None or obj.valor_meta == 0:
            return None
        base = obj.linea_base or 0
        alcanzado = obj.valor_alcanzado
        if alcanzado is None:
            return None
        avance = ((alcanzado - base) / (obj.valor_meta - base)) * 100 if obj.valor_meta != base else 0
        return round(float(avance), 1)

    def validate(self, attrs):
        for campo in ('linea_base', 'valor_meta', 'valor_alcanzado'):
            valor = attrs.get(campo)
            if valor is not None and valor < 0:
                raise serializers.ValidationError({campo: 'No se permiten valores negativos.'})
        valor_meta = attrs.get('valor_meta', getattr(self.instance, 'valor_meta', None))
        linea_base = attrs.get('linea_base', getattr(self.instance, 'linea_base', None))
        if valor_meta is not None and linea_base is not None and valor_meta <= linea_base:
            raise serializers.ValidationError({
                'valor_meta': 'El valor meta debe ser mayor a la línea base.'
            })
        return attrs


# ── HU-05: Registro de avances y evidencias ──────────────────────────────────

class EvidenciaAvanceSerializer(serializers.ModelSerializer):
    """T-87: evidencia de un avance (archivo PDF/JPG/JPEG/PNG o enlace de Drive)."""
    class Meta:
        model = EvidenciaAvance
        fields = ['id', 'tipo', 'archivo', 'enlace_drive', 'nombre', 'uploaded_at']
        read_only_fields = ['id', 'uploaded_at']

    def validate(self, attrs):
        # CA-04: coherencia archivo XOR enlace según el tipo declarado.
        tipo = attrs.get('tipo', getattr(self.instance, 'tipo', None))
        archivo = attrs.get('archivo', getattr(self.instance, 'archivo', None))
        enlace = attrs.get('enlace_drive', getattr(self.instance, 'enlace_drive', None))
        if tipo == 'archivo':
            if not archivo:
                raise serializers.ValidationError({'archivo': 'Debe adjuntar un archivo (PDF/JPG/JPEG/PNG).'})
            if enlace:
                raise serializers.ValidationError({'enlace_drive': 'No use enlace cuando el tipo es "archivo".'})
        elif tipo == 'enlace':
            if not enlace:
                raise serializers.ValidationError({'enlace_drive': 'Debe indicar un enlace de Google Drive.'})
            if archivo:
                raise serializers.ValidationError({'archivo': 'No adjunte archivo cuando el tipo es "enlace".'})
        return attrs


class AvanceActividadSerializer(serializers.ModelSerializer):
    """T-86: avance de una actividad, con sus evidencias vigentes (no eliminadas)."""
    evidencias = serializers.SerializerMethodField(read_only=True)
    autor_nombre = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = AvanceActividad
        fields = [
            'id', 'actividad', 'descripcion', 'estado_actividad', 'observaciones',
            'estado_revision', 'comentario_revision',
            'autor', 'autor_nombre', 'revisor', 'created_at', 'revisado_en',
            'evidencias',
        ]
        read_only_fields = [
            'id', 'estado_revision', 'comentario_revision',
            'autor', 'revisor', 'created_at', 'revisado_en',
        ]

    def get_evidencias(self, obj):
        qs = obj.evidencias.filter(eliminada=False)
        return EvidenciaAvanceSerializer(qs, many=True, context=self.context).data

    def get_autor_nombre(self, obj):
        if obj.autor_id:
            return f'{obj.autor.nombres} {obj.autor.apellidos}'.strip()
        return None

    def validate_descripcion(self, value):
        if not value or not str(value).strip():
            raise serializers.ValidationError('La descripción del avance es obligatoria.')
        return value

    def validate(self, attrs):
        # T-88: la actividad debe pertenecer al proyecto de la URL.
        proyecto_pk = self.context.get('proyecto_pk')
        actividad = attrs.get('actividad')
        if actividad is not None and proyecto_pk is not None and actividad.proyecto_id != int(proyecto_pk):
            raise serializers.ValidationError(
                {'actividad': 'La actividad no pertenece a este proyecto.'})
        return attrs


class ProyectoEjeSubitemSerializer(serializers.ModelSerializer):
    sub_eje_clave  = serializers.CharField(source='sub_eje.clave', read_only=True)
    sub_eje_nombre = serializers.CharField(source='sub_eje.nombre', read_only=True)

    class Meta:
        model = ProyectoEjeSubitem
        fields = ['id', 'sub_eje', 'sub_eje_clave', 'sub_eje_nombre', 'detalle']


class RevisionProyectoSerializer(serializers.ModelSerializer):
    revisor_nombre = serializers.SerializerMethodField()

    class Meta:
        model = RevisionProyecto
        fields = [
            'id', 'etapa', 'decision', 'comentario_tecnico', 'observaciones_secciones',
            'revisor_nombre', 'estado_anterior', 'estado_nuevo', 'created_at'
        ]
        
    def get_revisor_nombre(self, obj):
        return f"{obj.revisor.nombres} {obj.revisor.apellidos}".strip()


class HistorialEstadoProyectoSerializer(serializers.ModelSerializer):
    usuario_nombre = serializers.SerializerMethodField()

    class Meta:
        model = HistorialEstadoProyecto
        fields = [
            'id', 'estado_anterior', 'estado_nuevo', 'comentario',
            'usuario_nombre', 'created_at'
        ]

    def get_usuario_nombre(self, obj):
        return f"{obj.usuario.nombres} {obj.usuario.apellidos}".strip()


class NotificacionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notificacion
        fields = [
            'id', 'proyecto', 'tipo', 'titulo', 'mensaje',
            'leida', 'leida_en', 'created_at'
        ]


# ──────────────────────────────────────────────────────────────────────────────
# Main serializer
# ──────────────────────────────────────────────────────────────────────────────

CAMPOS_FORMATO_INFORME = (
    'fortalezas', 'oportunidades', 'aliados', 'debilidades', 'amenazas', 'estrategias',
    'resultado_grupo_destinatario', 'resultado_desarrollo_curricular',
    'lecciones_analisis', 'lecciones_reflexiones',
)


class InformeFormatoSerializer(serializers.ModelSerializer):
    """Secciones II, III y IV del formato oficial del Informe de Finalización."""

    class Meta:
        model = InformeFinalizacion
        fields = list(CAMPOS_FORMATO_INFORME)
        extra_kwargs = {campo: {'required': False, 'allow_blank': True} for campo in fields}


class InformeFinalSerializer(serializers.ModelSerializer):
    """Informe final que se registra al finalizar el proyecto (HU-07, T-124).

    Todos los campos son opcionales: solo se actualizan los que llegan en la
    peticion. Lo que quede vacio lo reporta el repositorio historico como
    `campos_pendientes` del informe final.
    """

    class Meta:
        model = ProyectoRSU
        fields = ['conclusiones', 'recomendaciones', 'lecciones_aprendidas', 'medio_difusion']
        extra_kwargs = {
            campo: {'required': False, 'allow_blank': True, 'allow_null': True}
            for campo in fields
        }


class ProyectoRSUSerializer(serializers.ModelSerializer):
    # Nested writable
    asignaturas = ProyectoAsignaturaSerializer(many=True, required=False)
    docentes_adicionales = ProyectoDocenteSerializer(many=True, required=False)
    actividades = ActividadProyectoSerializer(many=True, required=False)
    cronograma = CronogramaAccionSerializer(many=True, read_only=True)
    # Se suben y borran por /proyectos/<id>/documentos-sustento/ (multipart); aquí solo se leen.
    documentos_sustento = DocumentoSustentoProyectoSerializer(many=True, read_only=True)
    metas_indicadores = MetaIndicadorProyectoSerializer(many=True, required=False)
    ejes_subitems = ProyectoEjeSubitemSerializer(many=True, required=False)
    fuentes_financiamiento = FuenteFinanciamientoSerializer(many=True, read_only=True)
    
    # History and Reviews (Read-only)
    revisiones = RevisionProyectoSerializer(many=True, read_only=True)
    historial_estados = HistorialEstadoProyectoSerializer(many=True, read_only=True)

    # Read-only display fields
    beneficiarios_info = serializers.SerializerMethodField(read_only=True)
    ods_info = serializers.SerializerMethodField(read_only=True)
    objetivos_regionales_info = serializers.SerializerMethodField(read_only=True)
    objetivos_nacionales_info = serializers.SerializerMethodField(read_only=True)
    docente_responsable_nombre = serializers.CharField(
        source='docente_responsable.nombres', read_only=True)
    docente_responsable_detalle = serializers.SerializerMethodField(read_only=True)
    continuaciones_count = serializers.SerializerMethodField(read_only=True)
    ejes_rsu_info = serializers.SerializerMethodField(read_only=True)
    linea_estrategica_nombre = serializers.CharField(
        source='linea_estrategica.nombre', read_only=True)
    objetivo_institucional_nombre = serializers.CharField(
        source='objetivo_institucional.nombre', read_only=True)
    periodo_nombre = serializers.CharField(source='periodo.nombre', read_only=True)
    facultad_nombre = serializers.CharField(source='facultad.nombre', read_only=True)
    escuela_nombre = serializers.CharField(source='escuela.nombre', read_only=True)
    departamento_nombre = serializers.CharField(source='departamento.nombre', read_only=True)
    anio_carrera_display = serializers.CharField(source='get_anio_carrera_display', read_only=True)
    tipo_actividad_display = serializers.SerializerMethodField(read_only=True)
    fuente_financiamiento_display = serializers.CharField(
        source='get_fuente_financiamiento_display', read_only=True)
    porcentaje_ejecucion = serializers.DecimalField(
        max_digits=5, decimal_places=2, read_only=True)
    informe_finalizacion_estado = serializers.SerializerMethodField(read_only=True)
    constancia_aprobada = serializers.SerializerMethodField(read_only=True)
    ultima_observacion = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = ProyectoRSU
        fields = [
            # ── Identificación ────────────────────────────────────────────
            'id', 'codigo', 'estado', 'porcentaje_ejecucion',
            'es_continuacion', 'proyecto_origen', 'continuaciones_count',

            # ── Sección I - Datos Generales ───────────────────────────────
            'facultad', 'facultad_nombre',
            'escuela', 'escuela_nombre',
            'departamento', 'departamento_nombre',
            'semestre_academico',
            'titulo',
            'nro_docentes', 'docentes_participantes',
            'nro_estudiantes', 'observacion_estudiantes',
            'lugar_ejecucion',

            # 1.9 Beneficiarios
            'beneficiarios', 'beneficiarios_info', 'benef_otro_detalle',

            # 1.10 Eje RSU
            'ejes_rsu', 'ejes_rsu_info',
            'ejes_subitems',
            'eje_detalle',
            'linea_estrategica', 'linea_estrategica_nombre',
            'objetivo_institucional', 'objetivo_institucional_nombre',

            # 1.11 - 1.18
            'tipo_actividad', 'tipo_actividad_display', 'tipo_actividad_otro',
            'metas_indicadores',
            'fecha_inicio',
            'fecha_evaluacion_avance',
            'fechas_evaluacion_avance',
            'fecha_termino',
            'fecha_encuesta_docentes',
            'fecha_encuesta_alumnos',
            'fecha_encuesta_grupo_destinatario',

            # ── Sección II - Fundamentación ───────────────────────────────
            'fund_por_que_grupo',
            'fund_para_que_proyecto',
            'fund_mecanismo_ensenanza',

            # ── Sección III - Diagnóstico ─────────────────────────────────
            'diag_estado_grupo',
            'diag_problemas_detectados',
            'diag_aportes_formacion',
            'diag_justificacion_intervencion',

            # ── Sección IV - Objetivos ────────────────────────────────────
            'obj_logro_intervencion',
            'obj_mejora_curricular',

            # ── Sección V - Resultados ────────────────────────────────────
            'resultado_en_beneficiarios',
            'resultado_en_curriculo',
            'impacto_esperado',

            # ── Sección VI - Actividades ──────────────────────────────────
            'actividades',

            # ── Sección VII - Cronograma ──────────────────────────────────
            'cronograma',

            # ── Sección VIII - Recursos ───────────────────────────────────
            'rec_hum_docentes', 'rec_hum_administrativos',
            'rec_hum_estudiantes', 'rec_hum_egresados',
            'rec_hum_voluntarios', 'rec_hum_otros',
            'rec_mat_material_didactico', 'rec_mat_afiches',
            'rec_mat_equipos', 'rec_mat_utiles', 'rec_mat_otros',

            # ── Sección IX - Financiamiento ───────────────────────────────
            'monto_financiamiento',
            'fuente_financiamiento', 'fuente_financiamiento_display',
            'fuentes_financiamiento',
            'descripcion_gastos',
            'observaciones_financiamiento',
            'financiamiento_confirmado', 'financiamiento_fecha_confirmacion',

            # ── Clasificación académica ───────────────────────────────────
            'periodo', 'periodo_nombre',
            'docente_responsable', 'docente_responsable_nombre', 'docente_responsable_detalle',
            'anio_carrera', 'anio_carrera_display',
            'es_tesis_quinto_anio',

            # ── ODS ───────────────────────────────────────────────────────
            'ods', 'ods_info',

            # ── Matriz de alineamiento estratégico ────────────────────────
            'objetivos_regionales', 'objetivos_regionales_info',
            'objetivos_nacionales', 'objetivos_nacionales_info',

            # ── Asignaturas y docentes ────────────────────────────────────
            'asignaturas',
            'docentes_adicionales',

            # ── Estado y trazabilidad ─────────────────────────────────────
            'presentado_con_anticipacion',
            'conclusiones', 'recomendaciones',
            'lecciones_aprendidas', 'medio_difusion',
            'documentos_sustento',

            # ── Fechas y Estado ───────────────────────────────────────────
            'created_at', 'updated_at',
            'fecha_envio_revision', 'fecha_aprobacion',
            'fecha_inicio_ejecucion', 'fecha_cierre',

            # ── Historial y Revisiones (Módulo 4) ─────────────────────────
            'revisiones', 'ultima_observacion', 'historial_estados',

            # ── Finalización (HU-09) ──────────────────────────────────────
            'informe_finalizacion_estado', 'constancia_aprobada',
        ]
        read_only_fields = [
            'codigo', 'estado', 'created_at', 'updated_at', 'semestre_academico',
            'docente_responsable', 'es_continuacion', 'proyecto_origen',
            'fecha_envio_revision', 'fecha_aprobacion',
            'fecha_inicio_ejecucion', 'fecha_cierre',
            'financiamiento_confirmado', 'financiamiento_fecha_confirmacion',
        ]
        # Cantidades: no se aceptan negativos (antes llegaban a la base de
        # datos y la restricción CHECK respondía con error 500).
        extra_kwargs = {
            campo: {'min_value': 0}
            for campo in (
                'nro_docentes', 'nro_estudiantes',
                'rec_hum_docentes', 'rec_hum_administrativos', 'rec_hum_estudiantes',
                'rec_hum_egresados', 'rec_hum_voluntarios', 'rec_hum_otros',
            )
        }

    def get_beneficiarios_info(self, obj):
        return [{'id': b.id, 'codigo': b.codigo, 'label': b.label} for b in obj.beneficiarios.all()]

    def get_ods_info(self, obj):
        return [{'id': o.id, 'numero': o.numero, 'nombre': o.nombre} for o in obj.ods.all()]

    def get_ejes_rsu_info(self, obj):
        return [{'id': e.id, 'nombre': e.nombre} for e in obj.ejes_rsu.all()]

    def get_objetivos_regionales_info(self, obj):
        return [{'id': o.id, 'codigo': o.codigo, 'nombre': o.nombre} for o in obj.objetivos_regionales.all()]

    def get_objetivos_nacionales_info(self, obj):
        return [{'id': o.id, 'codigo': o.codigo, 'nombre': o.nombre} for o in obj.objetivos_nacionales.all()]

    def get_continuaciones_count(self, obj):
        return obj.continuaciones.count()

    def _informe(self, obj):
        try:
            return obj.informe_finalizacion
        except ProyectoRSU.informe_finalizacion.RelatedObjectDoesNotExist:
            return None

    def get_informe_finalizacion_estado(self, obj):
        informe = self._informe(obj)
        return informe.estado if informe else None

    def get_constancia_aprobada(self, obj):
        informe = self._informe(obj)
        return bool(informe and informe.constancia_aprobada)

    def get_ultima_observacion(self, obj):
        if obj.estado != 'observado':
            return None
        observadas = [
            r for r in obj.revisiones.all()
            if r.decision == 'observado' and r.etapa == 'planificacion'
        ]
        if not observadas:
            return None
        ultima = max(observadas, key=lambda r: r.created_at)
        revisor_nombre = ''
        if ultima.revisor_id:
            revisor_nombre = f'{ultima.revisor.nombres} {ultima.revisor.apellidos}'.strip()
        return {
            'id': ultima.id,
            'comentario_tecnico': ultima.comentario_tecnico,
            'observaciones_secciones': ultima.observaciones_secciones or {},
            'revisor_nombre': revisor_nombre,
            'created_at': ultima.created_at.isoformat(),
        }

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not data.get('fechas_evaluacion_avance') and instance.fecha_evaluacion_avance:
            data['fechas_evaluacion_avance'] = [instance.fecha_evaluacion_avance.isoformat()]
        return data

    def _validar_entero_no_negativo(self, campo, value):
        if isinstance(value, float) and not value.is_integer():
            raise serializers.ValidationError(f'El campo {campo} debe ser un número entero.')
        return value

    def validate_nro_docentes(self, value):
        return self._validar_entero_no_negativo('nro_docentes', value)

    def validate_nro_estudiantes(self, value):
        return self._validar_entero_no_negativo('nro_estudiantes', value)

    def validate_rec_hum_docentes(self, value):
        return self._validar_entero_no_negativo('rec_hum_docentes', value)

    def validate_rec_hum_administrativos(self, value):
        return self._validar_entero_no_negativo('rec_hum_administrativos', value)

    def validate_rec_hum_estudiantes(self, value):
        return self._validar_entero_no_negativo('rec_hum_estudiantes', value)

    def validate_rec_hum_egresados(self, value):
        return self._validar_entero_no_negativo('rec_hum_egresados', value)

    def validate_rec_hum_voluntarios(self, value):
        return self._validar_entero_no_negativo('rec_hum_voluntarios', value)

    def validate_rec_hum_otros(self, value):
        return self._validar_entero_no_negativo('rec_hum_otros', value)

    def validate_docentes_participantes(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError('Debe ser una lista de nombres.')
        nombres = []
        for nombre in value:
            if not isinstance(nombre, str) or not nombre.strip():
                raise serializers.ValidationError('Cada docente debe tener un nombre.')
            if len(nombre.strip()) > 200:
                raise serializers.ValidationError('Cada nombre admite hasta 200 caracteres.')
            nombres.append(nombre.strip())
        return nombres

    def get_docente_responsable_detalle(self, obj):
        u = obj.docente_responsable
        if not u:
            return None
        request = self.context.get('request')
        firma_url = None
        if u.firma_digital and request:
            firma_url = request.build_absolute_uri(u.firma_digital.url)
        return {
            'id': u.id,
            'nombres': u.nombres,
            'apellidos': u.apellidos,
            'correo_institucional': u.correo_institucional,
            'firma_digital': firma_url,
        }

    def get_tipo_actividad_display(self, obj):
        labels = {
            'programas_formativos': 'Programas formativos',
            'acompanamiento': 'Acompañamiento a sectores identificados',
            'asesoria': 'Asesoría',
            'acercamiento_comunidad': 'Iniciativas de acercamiento a la comunidad',
            'otro': 'Otros',
        }
        return [labels.get(t, t) for t in (obj.tipo_actividad or [])]

    def validate_tipo_actividad(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError('Debe ser una lista de tipos de actividad.')
        validos = ProyectoRSU.TIPOS_ACTIVIDAD_VALIDOS
        for v in value:
            if v not in validos:
                raise serializers.ValidationError(
                    f"'{v}' no es un tipo de actividad válido. Opciones: {validos}"
                )
        return value

    def _get(self, attrs, field):
        return attrs.get(field, getattr(self.instance, field, None))

    def _validate_facultad_relations(self, attrs):
        facultad = self._get(attrs, 'facultad')
        escuela = self._get(attrs, 'escuela')
        departamento = self._get(attrs, 'departamento')
        if facultad and escuela and escuela.facultad_id != facultad.pk:
            raise serializers.ValidationError(
                {'escuela': 'La escuela profesional no pertenece a la facultad seleccionada.'})
        if facultad and departamento and departamento.facultad_id != facultad.pk:
            raise serializers.ValidationError(
                {'departamento': 'El departamento académico no pertenece a la facultad seleccionada.'})

    def _validate_benef_otro(self, attrs):
        if 'beneficiarios' in attrs:
            beneficiarios = attrs['beneficiarios']
        elif self.instance is not None:
            beneficiarios = self.instance.beneficiarios.all()
        else:
            return
        codigos = [b.codigo for b in beneficiarios]
        if 'otro' in codigos:
            detalle = attrs.get('benef_otro_detalle', getattr(self.instance, 'benef_otro_detalle', ''))
            if not (detalle or '').strip():
                raise serializers.ValidationError(
                    {'benef_otro_detalle': 'Debe especificar el detalle cuando selecciona "Otro" como beneficiario.'})

    def _validate_eje_rsu(self, attrs):
        # 'ejes_rsu' es M2M: a diferencia de un FK, el valor no está en la
        # instancia como objeto directo sino como manager, y en attrs llega
        # como lista (aún no asignada al modelo).
        if 'ejes_rsu' in attrs:
            ejes = attrs['ejes_rsu']
        elif self.instance is not None:
            ejes = list(self.instance.ejes_rsu.all())
        else:
            ejes = []
        eje_detalle = self._get(attrs, 'eje_detalle')
        if any(e.nombre == 'Otros' for e in ejes) and not (eje_detalle or '').strip():
            raise serializers.ValidationError(
                {'eje_detalle': 'Debe describir el eje RSU cuando selecciona "Otros".'})

    def validate(self, attrs):
        self._validate_facultad_relations(attrs)
        self._validate_benef_otro(attrs)
        self._validate_eje_rsu(attrs)
        self._validate_fechas_proyecto(attrs)
        return attrs

    def validate_fechas_evaluacion_avance(self, value):
        if value is None:
            return []
        if not isinstance(value, list):
            raise serializers.ValidationError('Debe ser una lista de fechas en formato YYYY-MM-DD.')

        normalizadas = []
        parsed = []
        vistas = set()
        for item in value:
            raw = item.get('fecha') if isinstance(item, dict) else item
            if raw in (None, ''):
                continue
            try:
                fecha_dt = raw if isinstance(raw, date) else date.fromisoformat(str(raw).strip())
            except ValueError:
                raise serializers.ValidationError(
                    f'Fecha inválida "{raw}". Use el formato YYYY-MM-DD.')
            iso = fecha_dt.isoformat()
            if iso in vistas:
                raise serializers.ValidationError('No repita fechas de evaluación de avance.')
            if parsed and fecha_dt < parsed[-1]:
                raise serializers.ValidationError(
                    'Las fechas de evaluación deben estar en orden cronológico.')
            vistas.add(iso)
            parsed.append(fecha_dt)
            normalizadas.append(iso)
        return normalizadas

    def _validate_fechas_proyecto(self, attrs):
        inst = self.instance
        inicio = attrs.get('fecha_inicio', getattr(inst, 'fecha_inicio', None))
        termino = attrs.get('fecha_termino', getattr(inst, 'fecha_termino', None))
        if inicio and termino and termino < inicio:
            raise serializers.ValidationError(
                {'fecha_termino': 'La fecha de término no puede ser anterior a la fecha de inicio.'})

        clave_error = 'fecha_evaluacion_avance'
        if 'fechas_evaluacion_avance' in attrs:
            fechas_iso = attrs['fechas_evaluacion_avance']
            fechas_dt = [date.fromisoformat(f) for f in fechas_iso]
            attrs['fecha_evaluacion_avance'] = fechas_dt[0] if fechas_dt else None
            clave_error = 'fechas_evaluacion_avance'
        elif 'fecha_evaluacion_avance' in attrs:
            evaluacion = attrs['fecha_evaluacion_avance']
            attrs['fechas_evaluacion_avance'] = [evaluacion.isoformat()] if evaluacion else []
            fechas_dt = [evaluacion] if evaluacion else []
        else:
            existentes = getattr(inst, 'fechas_evaluacion_avance', None) or []
            fechas_dt = [date.fromisoformat(f) for f in existentes if f]
            if not fechas_dt and inst and inst.fecha_evaluacion_avance:
                fechas_dt = [inst.fecha_evaluacion_avance]

        for evaluacion in fechas_dt:
            if inicio and evaluacion < inicio:
                raise serializers.ValidationError(
                    {clave_error: 'La fecha de evaluación no puede ser anterior a la fecha de inicio.'})
            if termino and termino < evaluacion:
                raise serializers.ValidationError(
                    {'fecha_termino': 'La fecha de término no puede ser anterior a la fecha de evaluación de avance.'})

    def _save_nested_flat(self, proyecto, data_map, replace=False):
        """Crea o reemplaza objetos relacionados directamente al proyecto."""
        mapping = {
            'asignaturas':           ProyectoAsignatura,
            'docentes_adicionales':  ProyectoDocente,
            'actividades':           ActividadProyecto,
            'documentos_sustento':   DocumentoSustentoProyecto,
            'metas_indicadores':     MetaIndicadorProyecto,
        }
        for attr, items in data_map.items():
            if items is None:
                continue
            if attr == 'actividades':
                self._save_actividades(proyecto, items, replace)
                continue
            model = mapping[attr]
            if replace:
                qs = getattr(proyecto, attr).all()
                qs.delete()
            for item in items:
                model.objects.create(proyecto=proyecto, **item)

    def _save_actividades(self, proyecto, items, replace):
        # Borrar la actividad borra en cascada las acciones de su bloque.
        if replace:
            self._evitar_cronograma_vacio(proyecto, items)
            proyecto.actividades.all().delete()
            # Si el cliente manda las acciones dentro de cada actividad, esas son
            # las vigentes y las sueltas (formato anterior) ya no tienen dueño.
            # Sin acciones anidadas no se toca nada, para no perder datos.
            if any(item.get('acciones') for item in items):
                proyecto.cronograma.filter(actividad__isnull=True).delete()
        for item in items:
            acciones = item.pop('acciones', [])
            actividad = ActividadProyecto.objects.create(proyecto=proyecto, **item)
            for i, accion in enumerate(acciones, start=1):
                accion.setdefault('orden', i)
                CronogramaAccion.objects.create(proyecto=proyecto, actividad=actividad, **accion)

    def _evitar_cronograma_vacio(self, proyecto, items):
        """Un guardado no debe borrar en silencio todas las acciones ya registradas.

        Reemplazar las actividades borra sus acciones; si el cliente manda las
        actividades sin ninguna acción cuando el proyecto ya las tenía, casi
        seguro perdió la relación al cargar el formulario. Se pide confirmarlo.
        """
        if not items or any(item.get('acciones') for item in items):
            return
        if not proyecto.cronograma.filter(actividad__isnull=False).exists():
            return
        datos = getattr(self, 'initial_data', None) or {}
        if datos.get('confirmar_vaciar_cronograma') is True:
            return
        raise serializers.ValidationError(
            'El guardado dejaría el cronograma sin acciones, y el proyecto ya tiene acciones '
            'registradas. Envíe las acciones dentro de cada actividad, o confirme que desea '
            'vaciarlo con "confirmar_vaciar_cronograma": true.')

    @staticmethod
    def _sincronizar_semestre(validated_data):
        # El periodo académico es la única fuente del semestre: el texto
        # semestre_academico se deriva de él para no tener dos datos distintos.
        if 'periodo' in validated_data:
            periodo = validated_data['periodo']
            validated_data['semestre_academico'] = periodo.nombre if periodo else ''

    def _save_ejes_subitems(self, proyecto, subitems_data, replace=False):
        if subitems_data is None:
            return
        if replace:
            proyecto.ejes_subitems.all().delete()
        for item in subitems_data:
            ProyectoEjeSubitem.objects.create(proyecto=proyecto, **item)

    def create(self, validated_data):
        asignaturas_data   = validated_data.pop('asignaturas', [])
        docentes_data      = validated_data.pop('docentes_adicionales', [])
        actividades_data   = validated_data.pop('actividades', [])
        documentos_data    = validated_data.pop('documentos_sustento', [])
        metas_data         = validated_data.pop('metas_indicadores', [])
        ods_data           = validated_data.pop('ods', [])
        beneficiarios_data = validated_data.pop('beneficiarios', [])
        ejes_rsu_data      = validated_data.pop('ejes_rsu', [])
        objetivos_regionales_data = validated_data.pop('objetivos_regionales', [])
        objetivos_nacionales_data = validated_data.pop('objetivos_nacionales', [])
        subitems_data      = validated_data.pop('ejes_subitems', [])

        validated_data['docente_responsable'] = self.context['request'].user
        validated_data['estado'] = 'borrador'
        self._sincronizar_semestre(validated_data)

        # El código (número del proyecto) ya no se genera al crear: lo asigna
        # el Departamento al aprobar la planificación (ProyectoAprobarView).
        with transaction.atomic():
            proyecto = ProyectoRSU.objects.create(**validated_data)

            proyecto.ods.set(ods_data)
            proyecto.beneficiarios.set(beneficiarios_data)
            proyecto.ejes_rsu.set(ejes_rsu_data)
            proyecto.objetivos_regionales.set(objetivos_regionales_data)
            proyecto.objetivos_nacionales.set(objetivos_nacionales_data)
            self._save_nested_flat(proyecto, {
                'asignaturas':           asignaturas_data,
                'docentes_adicionales':  docentes_data,
                'actividades':           actividades_data,
                'documentos_sustento':   documentos_data,
                'metas_indicadores':     metas_data,
            }, replace=False)
            self._save_ejes_subitems(proyecto, subitems_data, replace=False)

        return proyecto

    def update(self, instance, validated_data):
        if instance.estado not in ['borrador', 'observado']:
            raise serializers.ValidationError(
                "No se puede editar un proyecto que está en revisión o ya aprobado.")

        asignaturas_data   = validated_data.pop('asignaturas', None)
        docentes_data      = validated_data.pop('docentes_adicionales', None)
        actividades_data   = validated_data.pop('actividades', None)
        documentos_data    = validated_data.pop('documentos_sustento', None)
        metas_data         = validated_data.pop('metas_indicadores', None)
        ods_data           = validated_data.pop('ods', None)
        beneficiarios_data = validated_data.pop('beneficiarios', None)
        ejes_rsu_data      = validated_data.pop('ejes_rsu', None)
        objetivos_regionales_data = validated_data.pop('objetivos_regionales', None)
        objetivos_nacionales_data = validated_data.pop('objetivos_nacionales', None)
        subitems_data      = validated_data.pop('ejes_subitems', None)
        self._sincronizar_semestre(validated_data)

        with transaction.atomic():
            changed_fields = list(validated_data.keys())
            for attr, value in validated_data.items():
                setattr(instance, attr, value)
            instance.save(update_fields=list(set(changed_fields + ['updated_at'])))

            if ods_data is not None:
                instance.ods.set(ods_data)
            if beneficiarios_data is not None:
                instance.beneficiarios.set(beneficiarios_data)
            if ejes_rsu_data is not None:
                instance.ejes_rsu.set(ejes_rsu_data)
            if objetivos_regionales_data is not None:
                instance.objetivos_regionales.set(objetivos_regionales_data)
            if objetivos_nacionales_data is not None:
                instance.objetivos_nacionales.set(objetivos_nacionales_data)

            self._save_nested_flat(instance, {
                'asignaturas':           asignaturas_data,
                'docentes_adicionales':  docentes_data,
                'actividades':           actividades_data,
                'documentos_sustento':   documentos_data,
                'metas_indicadores':     metas_data,
            }, replace=True)
            self._save_ejes_subitems(instance, subitems_data, replace=True)

        return instance
