import React, { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { FiLoader } from 'react-icons/fi';
import { useToast } from '../../shared/context/ToastContext';
import { proyectoApi } from '../../shared/api/proyectos/proyectoApi';
import NuevoProyecto from './NuevoProyecto';

export default function EditarProyecto() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { showToast } = useToast();
  const [cargando, setCargando] = useState(true);

  useEffect(() => {
    const fetchProyecto = async () => {
      try {
        // Usamos el API centralizado en lugar de axios directo
        const data = await proyectoApi.obtenerProyectoPorId(id);

        // 1. MAPEAMOS DEL BACKEND AL FORMATO EXACTO DEL FRONTEND
        // Detalle de la ultima observacion del Departamento, para mostrarla
        // al docente mientras corrige el proyecto (reportado por Maria-UNSA:
        // el comentario tecnico ya lo devuelve el backend en `revisiones`,
        // pero esta pantalla nunca lo leia).
        const observaciones = Array.isArray(data.revisiones)
          ? data.revisiones.filter(r => r.decision === 'observado')
          : [];
        const ultimaObservacion = observaciones.length > 0
          ? [...observaciones].sort((a, b) => new Date(b.created_at) - new Date(a.created_at))[0]
          : null;

        // El backend ya entrega `ultima_observacion` (con observaciones_secciones).
        const obsBackend = data.ultima_observacion || null;

        const frontendDraft = {
          id: data.id,
          estado: data.estado || '',
          ultima_observacion: obsBackend ? {
            comentario: obsBackend.comentario_tecnico || '',
            revisor: obsBackend.revisor_nombre || '',
            fecha: obsBackend.created_at || '',
            secciones: obsBackend.observaciones_secciones || {},
          } : ultimaObservacion ? {
            secciones: ultimaObservacion.observaciones_secciones || {},
            comentario: ultimaObservacion.comentario_tecnico || '',
            revisor: ultimaObservacion.revisor_nombre || '',
            fecha: ultimaObservacion.created_at || '',
          } : null,
          // Paso 1
          facultad: data.facultad || '',
          facultad_nombre: data.facultad_nombre || '',
          escuela: data.escuela || '',
          escuela_nombre: data.escuela_nombre || '',
          departamento: data.departamento || '',
          departamento_nombre: data.departamento_nombre || '',
          periodo: data.periodo || '',
          periodo_nombre: data.periodo_nombre || '',
          anio_carrera: data.anio_carrera || '',
          es_tesis_quinto_anio: data.es_tesis_quinto_anio || false,
          semestre: data.semestre_academico || '',
          asignaturas: data.asignaturas?.length > 0 ? data.asignaturas.map(a => a.nombre_asignatura).join(', ') : '',
          titulo: data.titulo || '',
          numDocentes: data.nro_docentes || 0,
          docentesParticipantes: data.docentes_participantes || [],
          numEstudiantes: data.nro_estudiantes || 0,
          lugar: data.lugar_ejecucion || '',
          // Ids del catálogo de tipos de beneficiario (punto 1.9).
          // `beneficiarios` llega como lista de ids; `beneficiarios_info`
          // como [{ id, codigo, label }] por si el primero no viniera.
          beneficiarios: (Array.isArray(data.beneficiarios) && data.beneficiarios.length > 0
            ? data.beneficiarios
            : (data.beneficiarios_info || []))
            .map(b => (typeof b === 'object' && b !== null ? Number(b.id) : Number(b)))
            .filter(idBenef => Number.isInteger(idBenef) && idBenef > 0),
          benef_otro_detalle: data.benef_otro_detalle || '',
          eje_rsu: data.eje_rsu || null,
          ejes_subitems: data.ejes_subitems || [],
          eje_detalle: data.eje_detalle || "",
          tiposActividad: Array.isArray(data.tipo_actividad) ? data.tipo_actividad : [],
          tipoActividadOtro: data.tipo_actividad_otro || '',
          metas_indicadores: Array.isArray(data.metas_indicadores) ? data.metas_indicadores.map(meta => ({
            id: meta.id || null,
            meta_descripcion: meta.meta_descripcion || '',
            indicador_nombre: meta.indicador_nombre || '',
            unidad_medida: meta.unidad_medida || '',
            linea_base: meta.linea_base ?? '',
            valor_meta: meta.valor_meta ?? '',
            valor_alcanzado: meta.valor_alcanzado ?? '',
            metodo_verificacion: meta.metodo_verificacion || '',
            fuente_verificacion: meta.fuente_verificacion || '',
            orden: meta.orden || 0,
          })) : [],
          fechaInicio: data.fecha_inicio || '',
          fechaEvaluacion: data.fecha_evaluacion_avance || '',
          fechasEvaluacion: (() => {
            const lista = Array.isArray(data.fechas_evaluacion_avance)
              ? data.fechas_evaluacion_avance
                  .map((f) => (typeof f === 'object' && f ? f.fecha : f))
                  .filter(Boolean)
              : [];
            if (lista.length > 0) return lista;
            return [data.fecha_evaluacion_avance || ''];
          })(),
          fechaTermino: data.fecha_termino || '',
          encuestaDocentes: data.fecha_encuesta_docentes || '',
          encuestaEstudiantes: data.fecha_encuesta_alumnos || '',
          encuestaDestinatarios: data.fecha_encuesta_grupo_destinatario || '',

          // Paso 2
          fund_razonGrupo: data.fund_por_que_grupo || '',
          fund_proposito: data.fund_para_que_proyecto || '',
          fund_metodologia: data.fund_mecanismo_ensenanza || '',

          // Paso 3
          diag_estadoActual: data.diag_estado_grupo || '',
          diag_problemas: data.diag_problemas_detectados || '',
          diag_aportes: data.diag_aportes_formacion || '',
          diag_justificacion: data.diag_justificacion_intervencion || '',

          // Paso 4
          obj_lograrBeneficiario: data.obj_logro_intervencion || '',
          obj_mejorarCurricular: data.obj_mejora_curricular || '',
          ods: data.ods || [],

          // Paso 5
          resultado_en_beneficiarios: data.resultado_en_beneficiarios || '',
          resultado_en_curriculo: data.resultado_en_curriculo || '',

          // Paso 6: Actividades
          actividades: data.actividades?.length > 0 ? data.actividades.map(act => ({
            id: act.id,
            orden: act.orden,
            nombre: act.nombre || '',
            descripcion: act.descripcion || '',
            curso_vinculado: act.curso_vinculado || '',
            responsable: act.responsable || '',
            fecha: act.fecha || '',
            evidencia_esperada: act.evidencia_esperada || ''
          })) : [{ nombre: '', descripcion: '', curso_vinculado: '', responsable: '', fecha: '', evidencia_esperada: '' }],

          // Paso 7: Cronograma
          cronogramas: data.cronograma?.length > 0 ? data.cronograma.map(cro => ({
            // Sin actividad_id la acción pierde su actividad y se borra al guardar.
            actividad_id: cro.actividad != null ? String(cro.actividad) : '',
            orden: cro.orden,
            descripcion: cro.descripcion || '',
            fecha_inicio: cro.fecha_inicio || '',
            fecha_fin: cro.fecha_fin || '',
            responsable: cro.responsable || '',
            evidencia_esperada: cro.evidencia_esperada || '',
            estado_avance: cro.estado_avance || 'pendiente'
          })) : [{ descripcion: '', fecha_inicio: '', fecha_fin: '', responsable: '', estado_avance: 'pendiente' }],

          // Paso 8: Recursos
          recursos: {
            rec_hum_docentes: data.rec_hum_docentes || 0,
            rec_hum_administrativos: data.rec_hum_administrativos || 0,
            rec_hum_estudiantes: data.rec_hum_estudiantes || 0,
            rec_hum_egresados: data.rec_hum_egresados || 0,
            rec_hum_voluntarios: data.rec_hum_voluntarios || 0,
            rec_hum_otros: data.rec_hum_otros || 0,
            rec_mat_material_didactico: data.rec_mat_material_didactico || '',
            rec_mat_afiches: data.rec_mat_afiches || '',
            rec_mat_equipos: data.rec_mat_equipos || '',
            rec_mat_utiles: data.rec_mat_utiles || '',
            rec_mat_otros: data.rec_mat_otros || '',
          },

          // Paso 9: Financiamiento
          fuentes_financiamiento: data.fuentes_financiamiento?.length > 0 ? data.fuentes_financiamiento.map(fuente => ({
            id: fuente.id,
            fuente_financiamiento: fuente.fuente || '',
            monto_financiamiento: fuente.monto || '',
            descripcion_fuente: fuente.descripcion || '',
            partidas: fuente.partidas?.length > 0 ? fuente.partidas.map(part => ({
              id: part.id,
              categoria: part.categoria || '',
              tipo_recurso: part.tipo_recurso || 'material',
              descripcion: part.descripcion || '',
              unidad: part.unidad || 'Unidad',
              cantidad: part.cantidad || 1,
              costo_unitario: part.costo_unitario || ''
            })) : []
          })) : []
        };

        // 2. GUARDAMOS EN LOCALSTORAGE
        localStorage.setItem('rsu_draft', JSON.stringify(frontendDraft));
        setCargando(false);

      } catch (error) {
        console.error("Error al obtener el proyecto para editar:", error);
        showToast('error', "No se pudo cargar la información del proyecto.");
        navigate('/proyectos');
      }
    };

    fetchProyecto();
  }, [id, navigate, showToast]);

  if (cargando) {
    return (
      <div className="min-h-screen bg-slate-50 flex flex-col items-center justify-center">
        <FiLoader className="animate-spin text-[#b1122b] text-5xl mb-4" />
        <h2 className="text-xl font-bold text-slate-700">Cargando proyecto...</h2>
        <p className="text-slate-500">Preparando los datos para edición</p>
      </div>
    );
  }

  return <NuevoProyecto />;
}