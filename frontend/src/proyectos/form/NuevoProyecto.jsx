
import React from "react";
import { useNavigate } from "react-router-dom";
import { FiAlertTriangle } from "react-icons/fi";
import { useFormRSU } from "./hooks/useFormRSU";
import Layout from "../../shared/layout/Layout";

import Stepper from "./components/Stepper";
import FormFooter from "./components/FormFooter";
import DatosGenerales from "./components/forms/DatosGenerales";
import Fundamentacion from "./components/forms/Fundamentacion";
import Diagnostico from "./components/forms/Diagnostico";
import Objetivos from "./components/forms/Objetivos";
import Resultados from "./components/forms/Resultados";
import Actividades from "./components/forms/Actividades";
import Cronograma from "./components/forms/Cronograma";
import Recursos from "./components/forms/Recursos";
import Financiamiento from "./components/forms/Financiamiento";

export default function NuevoProyecto() {
  const {
    step,
    formData,
    pasosCompletados,
    updateData,
    nextStep,
    prevStep,
    goToStep,
    handleCancelar,
    enviarProyectoBackend,
    isSubmitting,
    mostrarErrores,
    // Beneficiarios (catálogo GET /api/v1/tipos-beneficiario/).
    tiposBeneficiario,
    cargandoBeneficiarios,
    cargarTiposBeneficiario,
    alternarBeneficiario,
    // Documentos de sustento.
    documentosSustento,
    cargandoDocumentos,
    subiendoDocumento,
    subirDocumentoSustento,
    cargarDocumentosSustento,
    eliminarDocumentoSustento
  } = useFormRSU();

  const navigate = useNavigate();

  const SECCION_POR_PASO = {
    1: "datos_generales", 2: "fundamentacion", 3: "diagnostico",
    4: "objetivos", 5: "resultados", 6: "actividades",
    7: "cronograma", 8: "recursos", 9: "financiamiento",
  };
  const seccionesObs = formData.ultima_observacion?.secciones || {};
  const pasosObservados =
    formData.estado === "observado"
      ? Object.entries(SECCION_POR_PASO)
          .filter(([, clave]) => String(seccionesObs[clave] || "").trim())
          .map(([n]) => Number(n))
      : [];
  const observacionPasoActual = String(
    seccionesObs[SECCION_POR_PASO[step]] || ""
  ).trim();

  const handleCancelarYGuardarBorrador = () => {
    handleCancelar();
  };

  const handleFinalizarYEnviar = async () => {
    const exito = await enviarProyectoBackend("EN_REVISION");

    if (exito) {
      navigate("/proyectos");
    }
  };

  const handleGuardarBorrador = async () => {
    const exito = await enviarProyectoBackend("BORRADOR");

    if (exito) {
      navigate("/proyectos");
    }
  };

  return (
    <Layout>
      <main className="flex min-h-[calc(100vh-64px)] w-full flex-1 flex-col space-y-6 p-6 pb-28 md:p-8 md:pb-28">
        {/* ENCABEZADO */}
        <div className="flex flex-col gap-3 border-b border-slate-200 pb-4 sm:flex-row sm:items-end sm:justify-between">
          <div className="min-w-0">
            <h1 className="text-xl font-bold text-slate-800 md:text-2xl">
              Nuevo Proyecto RSU
            </h1>

            <p className="mt-1 text-sm text-slate-500">
              Formato Oficial OURS - Universidad Nacional de San Agustín
            </p>
          </div>

          <button
            type="button"
            onClick={handleCancelarYGuardarBorrador}
            className="flex h-9 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-semibold text-slate-600 transition-colors hover:bg-slate-50"
          >
            Cancelar
          </button>
        </div>

        {/* AVISO DE PROYECTO OBSERVADO */}
        {formData.estado === "observado" &&
          formData.ultima_observacion && (
            <div className="flex gap-3 rounded-xl border border-amber-300 bg-amber-50 p-4">
              <FiAlertTriangle className="mt-0.5 shrink-0 text-xl text-amber-500" />

              <div className="min-w-0">
                <p className="m-0 text-sm font-bold text-amber-800">
                  Este proyecto fue observado
                  {formData.ultima_observacion.revisor
                    ? ` por ${formData.ultima_observacion.revisor}`
                    : ""}
                </p>

                <p className="mt-1 whitespace-pre-wrap text-sm text-amber-900">
                  {formData.ultima_observacion.comentario}
                </p>

                <p className="mt-2 text-xs text-amber-600">
                  Corrige lo indicado antes de volver a enviarlo a revisión.
                </p>
              </div>
            </div>
          )}

        {/* OBSERVACIÓN ESPECÍFICA DEL PASO ACTUAL */}
        {formData.estado === "observado" && observacionPasoActual && (
          <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            <p className="m-0 font-semibold">Observación del Departamento en esta sección:</p>
            <p className="m-0 mt-1 whitespace-pre-wrap">{observacionPasoActual}</p>
          </div>
        )}

        {/* PASOS DEL FORMULARIO */}
        <Stepper
          currentStep={step}
          pasosCompletados={pasosCompletados}
          pasosObservados={pasosObservados}
          goToStep={goToStep}
        />

        {/* CONTENIDO DEL FORMULARIO */}
        <section className="w-full min-h-[500px] flex-1 rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="min-h-[500px] p-4 md:p-6 lg:p-8">
            <div>
              {step === 1 && (
                <DatosGenerales
                  data={formData}
                  updateData={updateData}
                  tiposBeneficiario={tiposBeneficiario}
                  cargandoBeneficiarios={cargandoBeneficiarios}
                  alternarBeneficiario={alternarBeneficiario}
                  cargarTiposBeneficiario={cargarTiposBeneficiario}
                />
              )}

              {step === 2 && (
                <Fundamentacion
                  data={formData}
                  updateData={updateData}
                />
              )}

              {step === 3 && (
                <Diagnostico
                  data={formData}
                  updateData={updateData}
                />
              )}

              {step === 4 && (
                <Objetivos
                  data={formData}
                  updateData={updateData}
                />
              )}

              {step === 5 && (
                <Resultados
                  data={formData}
                  updateData={updateData}
                />
              )}

              {step === 6 && (
                <Actividades
                  data={formData}
                  updateData={updateData}
                />
              )}

              {step === 7 && (
                <Cronograma
                  data={formData}
                  updateData={updateData}
                  mostrarErrores={mostrarErrores(7)}
                />
              )}

              {step === 8 && (
                <Recursos
                  data={formData}
                  updateData={updateData}
                  mostrarErrores={mostrarErrores(8)}
                />
              )}

              {step === 9 && (
                <Financiamiento
                  data={formData}
                  updateData={updateData}
                  documentosSustento={documentosSustento}
                  cargandoDocumentos={cargandoDocumentos}
                  subiendoDocumento={subiendoDocumento}
                  subirDocumentoSustento={subirDocumentoSustento}
                  cargarDocumentosSustento={cargarDocumentosSustento}
                  eliminarDocumentoSustento={eliminarDocumentoSustento}
                />
              )}
            </div>
          </div>
        </section>
      </main>

      {/* NAVEGACIÓN Y ACCIONES DEL FORMULARIO */}
      <FormFooter
        step={step}
        nextStep={nextStep}
        prevStep={prevStep}
        enviarProyectoBackend={handleFinalizarYEnviar}
        guardarBorrador={handleGuardarBorrador}
        isSubmitting={isSubmitting}
      />
    </Layout>
  );
}
