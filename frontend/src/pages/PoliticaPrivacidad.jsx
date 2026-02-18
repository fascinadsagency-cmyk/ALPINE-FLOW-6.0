import { useNavigate } from "react-router-dom";
import { ArrowLeft } from "lucide-react";

const NAV_GRADIENT = "linear-gradient(135deg, #1e3a8a 0%, #7c3aed 50%, #ec4899 100%)";

export default function PoliticaPrivacidad() {
  const navigate = useNavigate();
  return (
    <div className="min-h-screen bg-slate-50">
      {/* Header */}
      <nav className="sticky top-0 z-50 border-b border-purple-500/20" style={{ background: NAV_GRADIENT }}>
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <button onClick={() => navigate("/landing")} className="flex items-center gap-2 text-white/90 hover:text-white transition-colors">
            <ArrowLeft className="h-4 w-4" />
            <span className="font-semibold text-sm">Volver</span>
          </button>
          <img src="/logo.png" alt="SkiFlow Rental" className="h-7 w-auto object-contain" />
          <div className="w-16" />
        </div>
      </nav>

      {/* Contenido */}
      <main className="max-w-4xl mx-auto px-4 sm:px-6 py-12 sm:py-16">
        <div className="bg-white rounded-2xl shadow-sm border border-slate-100 p-8 sm:p-12">
          {/* Título */}
          <div className="mb-10 pb-8 border-b border-slate-100">
            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-semibold text-purple-700 bg-purple-50 mb-4">
              RGPD · Legal
            </div>
            <h1 className="text-3xl sm:text-4xl font-black text-slate-900 mb-3" style={{ fontFamily: "Plus Jakarta Sans" }}>
              Política de Privacidad
            </h1>
            <p className="text-slate-500 text-sm">Última actualización: enero de 2025 · FASCINADS SOLUCIONES SL</p>
          </div>

          {/* ZONA DE TEXTO LEGAL — pegar contenido aquí */}
          <div className="prose prose-slate max-w-none text-slate-700 leading-relaxed">
            <p className="text-slate-400 italic text-sm p-6 bg-slate-50 rounded-xl border-2 border-dashed border-slate-200">
              📋 Aquí irá el texto completo de la Política de Privacidad.<br />
              Pégalo cuando estés listo y reemplaza este bloque.
            </p>
          </div>
        </div>
      </main>

      {/* Footer mínimo */}
      <footer className="border-t border-slate-200 py-8 mt-8">
        <div className="max-w-4xl mx-auto px-4 flex flex-col sm:flex-row items-center justify-between gap-4 text-sm text-slate-400">
          <p>&copy; 2026 SkiFlow Rental · FASCINADS SOLUCIONES SL</p>
          <div className="flex gap-4">
            <a href="/politica-privacidad" className="hover:text-slate-600 transition-colors">Privacidad</a>
            <a href="/politica-cookies" className="hover:text-slate-600 transition-colors">Cookies</a>
          </div>
        </div>
      </footer>
    </div>
  );
}
