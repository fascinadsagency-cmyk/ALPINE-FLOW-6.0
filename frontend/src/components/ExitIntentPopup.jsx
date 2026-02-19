/**
 * ExitIntentPopup — Pop-up de retención para usuarios que intentan abandonar el sitio.
 *
 * Estrategia dual:
 *  1. `beforeunload` → diálogo nativo del navegador (cierre/recarga de pestaña)
 *  2. Movimiento del cursor hacia fuera de la ventana (mouseout en document) → popup custom
 *
 * Solo se muestra en usuarios NO autenticados (marketing / landing page).
 * Para usuarios autenticados dentro del dashboard, no mostramos nada.
 */

import { useState, useEffect, useRef, useCallback } from "react";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";

const ExitIntentPopup = () => {
  const [open, setOpen] = useState(false);
  const shownRef = useRef(false); // only show once per session
  const isAuthenticated = !!localStorage.getItem("token");

  const handleMouseOut = useCallback((e) => {
    // Trigger when cursor leaves through the top of the viewport
    if (e.clientY <= 5 && !shownRef.current && !isAuthenticated) {
      shownRef.current = true;
      setOpen(true);
    }
  }, [isAuthenticated]);

  useEffect(() => {
    // Don't bind anything for authenticated users
    if (isAuthenticated) return;

    // Mouse exit intent
    document.addEventListener("mouseout", handleMouseOut);

    // Beforeunload: native browser dialog (only for tab close / navigation away)
    const handleBeforeUnload = (e) => {
      if (shownRef.current) return; // already shown once
      e.preventDefault();
      e.returnValue = ""; // triggers browser's native dialog
    };
    window.addEventListener("beforeunload", handleBeforeUnload);

    return () => {
      document.removeEventListener("mouseout", handleMouseOut);
      window.removeEventListener("beforeunload", handleBeforeUnload);
    };
  }, [isAuthenticated, handleMouseOut]);

  // Don't render for authenticated dashboard users
  if (isAuthenticated) return null;

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="sm:max-w-md p-0 overflow-hidden border-0 shadow-2xl rounded-2xl">
        {/* Gradient header */}
        <div className="bg-gradient-to-br from-blue-600 to-indigo-700 p-8 text-white text-center">
          <div className="text-5xl mb-3">⛷️</div>
          <h2 className="text-2xl font-black tracking-tight">¡Espera un momento!</h2>
          <p className="text-blue-100 mt-2 text-sm">
            No te vayas todavía. SkiFlow puede transformar tu negocio de alquiler.
          </p>
        </div>

        {/* Body */}
        <div className="p-6 space-y-5 bg-white">
          {/* Value props */}
          <div className="space-y-3">
            {[
              { icon: "⚡", text: "Gestiona alquileres en segundos con código de barras" },
              { icon: "💰", text: "Control total de caja: efectivo, tarjeta y cobros mixtos" },
              { icon: "📊", text: "Informes en tiempo real para tomar mejores decisiones" },
              { icon: "🎿", text: "Pensado 100% para tiendas de alquiler de esquí" },
            ].map(({ icon, text }) => (
              <div key={text} className="flex items-center gap-3">
                <span className="text-xl flex-shrink-0">{icon}</span>
                <p className="text-sm text-slate-700">{text}</p>
              </div>
            ))}
          </div>

          {/* CTA */}
          <div className="space-y-2 pt-2">
            <Button
              className="w-full h-12 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white font-bold text-base rounded-xl shadow-lg"
              onClick={() => {
                setOpen(false);
                window.location.href = "/registro";
              }}
            >
              🚀 Prueba gratis 14 días
            </Button>
            <button
              className="w-full text-xs text-slate-400 hover:text-slate-500 py-1"
              onClick={() => setOpen(false)}
            >
              No, prefiero seguir gestionando todo a mano
            </button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
};

export default ExitIntentPopup;
