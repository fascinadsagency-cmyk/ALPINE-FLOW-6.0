import { useState, useEffect } from "react";
import { X, Cookie, Shield, ChevronDown, ChevronUp, ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";

// ─── POLÍTICAS ────────────────────────────────────────────────────────────────

function PolicyModal({ type, onClose }) {
  const isPrivacy = type === "privacy";
  const title = isPrivacy ? "Política de Privacidad" : "Política de Cookies";

  const PrivacyContent = () => (
    <div className="space-y-6 text-sm text-slate-600 leading-relaxed">
      <p>Queremos invitarte personalmente a leer esta política en donde obtendrás información completa y transparente sobre cómo se recaban tus datos en esta web, la finalidad con la que se utiliza esa información, los sistemas de captura así como las herramientas que utilizo para gestionar esa información.</p>
      <p>Esta política define las condiciones establecidas para los siguientes dominios: <strong>https://fascinads.com</strong></p>
      <p>Dicho dominio es responsabilidad de <strong>FASCINADS SOLUCIONES SL</strong> que obra también como responsable de toda la información recabada mediante dichos enlaces.</p>

      <h3 className="text-base font-bold text-slate-800">Responsable del tratamiento</h3>
      <ul className="space-y-1">
        <li><strong>Identidad:</strong> FASCINADS SOLUCIONES SL</li>
        <li><strong>NIF/CIF:</strong> B70880182</li>
        <li><strong>Dirección:</strong> Calle Arrayanes nº 2, 4ª Planta, Letra M, 18199 Cájar, Granada</li>
        <li><strong>Email:</strong> hola@fascinads.com</li>
      </ul>

      <h3 className="text-base font-bold text-slate-800">Principios que aplicaremos</h3>
      <ul className="space-y-2 list-disc list-inside">
        <li><strong>Licitud, lealtad y transparencia:</strong> Siempre requeriremos tu consentimiento para el tratamiento de tus datos personales.</li>
        <li><strong>Minimización de datos:</strong> Solo solicitaremos datos estrictamente necesarios.</li>
        <li><strong>Limitación del plazo de conservación:</strong> Los datos se conservarán durante el tiempo necesario para los fines del tratamiento.</li>
        <li><strong>Integridad y confidencialidad:</strong> Tus datos serán tratados garantizando una seguridad adecuada.</li>
      </ul>

      <h3 className="text-base font-bold text-slate-800">Tus derechos</h3>
      <p>Las personas interesadas tienen derecho a: solicitar el acceso a los datos personales, solicitar su rectificación o supresión, solicitar la limitación de su tratamiento, oponerse al tratamiento y solicitar la portabilidad de los datos.</p>
      <p>Para ejercer tus derechos, puedes contactar en: <strong>hola@fascinads.com</strong></p>

      <h3 className="text-base font-bold text-slate-800">Finalidad del tratamiento</h3>
      <p>Los datos facilitados se utilizan para responder a requerimientos de usuarios, gestionar suscripciones, enviar boletines y mejorar los servicios ofrecidos. Esta web utiliza Google Analytics para análisis estadístico del tráfico web.</p>

      <h3 className="text-base font-bold text-slate-800">Legitimación</h3>
      <p>La base legal para el tratamiento de tus datos es el <strong>consentimiento</strong> del interesado.</p>

      <h3 className="text-base font-bold text-slate-800">Conservación de datos</h3>
      <p>Los datos personales proporcionados se conservarán hasta que no se solicite su supresión por el interesado.</p>

      <h3 className="text-base font-bold text-slate-800">Destinatarios</h3>
      <p>FASCINADS SOLUCIONES SL comparte datos con los siguientes prestadores: Google Analytics (análisis web), plataformas de email marketing, y servicio de hosting. No se venden, alquilan ni ceden datos a terceros sin consentimiento previo.</p>

      <h3 className="text-base font-bold text-slate-800">Seguridad</h3>
      <p>Esta web incluye un certificado SSL. Toda la transmisión de datos entre servidor y usuario está totalmente cifrada. Se aplican todas las medidas técnicas y organizativas de seguridad establecidas en la legislación vigente.</p>

      <p className="text-xs text-slate-400 pt-4 border-t border-slate-100">FASCINADS SOLUCIONES SL se reserva el derecho a modificar esta política para adaptarla a novedades legislativas. Esta web cumple con el RGPD (UE) 2016/679, la LOPD 15/1999 y la LSSICE 34/2002.</p>
    </div>
  );

  const CookiesContent = () => (
    <div className="space-y-6 text-sm text-slate-600 leading-relaxed">
      <p>Este portal, al igual que la mayoría de portales en Internet, usa cookies para mejorar la experiencia de navegación del usuario.</p>

      <h3 className="text-base font-bold text-slate-800">¿Qué son las cookies?</h3>
      <p>Las cookies son pequeños archivos que algunas plataformas pueden instalar en su ordenador, smartphone o tableta al acceder a las mismas. Permiten almacenar preferencias de navegación, recopilar información estadística y permitir ciertas funcionalidades técnicas.</p>

      <h3 className="text-base font-bold text-slate-800">Tipos de cookies que utilizamos</h3>
      <div className="space-y-3">
        <div className="p-3 bg-slate-50 rounded-lg">
          <p className="font-semibold text-slate-700">Cookies de mejora del rendimiento</p>
          <p>Conservan tus preferencias para que no tengas que reconfigurar herramientas o servicios cada vez que visitas nuestro portal.</p>
        </div>
        <div className="p-3 bg-slate-50 rounded-lg">
          <p className="font-semibold text-slate-700">Cookies de análisis estadístico</p>
          <p>Permiten cuantificar el número de visitantes y analizar estadísticamente el uso que hacen los usuarios de nuestros servicios. <strong>Google Analytics</strong> es el servicio analítico utilizado.</p>
        </div>
        <div className="p-3 bg-slate-50 rounded-lg">
          <p className="font-semibold text-slate-700">Cookies publicitarias / Remarketing</p>
          <p>Permiten gestionar espacios publicitarios y realizar remarketing a través de <strong>Google AdWords</strong> y <strong>Facebook Ads</strong>.</p>
        </div>
        <div className="p-3 bg-slate-50 rounded-lg">
          <p className="font-semibold text-slate-700">Cookies de registro</p>
          <p>Te identifican como usuario registrado y facilitan tu navegación mientras estés en la plataforma.</p>
        </div>
      </div>

      <h3 className="text-base font-bold text-slate-800">Cookies de terceros</h3>
      <ul className="space-y-1 list-disc list-inside">
        <li>Google Analytics — análisis de tráfico web</li>
        <li>Google AdWords — remarketing y publicidad</li>
        <li>Facebook Ads — remarketing y publicidad</li>
        <li>Redes sociales (Facebook, Twitter, Instagram, LinkedIn, YouTube)</li>
      </ul>

      <h3 className="text-base font-bold text-slate-800">¿Cómo configurar mis preferencias?</h3>
      <p>Puedes permitir, bloquear o eliminar las cookies instaladas en tu equipo mediante la configuración de las opciones de tu navegador:</p>
      <ul className="space-y-1 list-disc list-inside">
        <li><a href="https://support.google.com/chrome/answer/95647" target="_blank" rel="noopener noreferrer" className="text-purple-600 hover:underline">Google Chrome</a></li>
        <li><a href="https://support.mozilla.org/es/kb/habilitar-y-deshabilitar-cookies" target="_blank" rel="noopener noreferrer" className="text-purple-600 hover:underline">Mozilla Firefox</a></li>
        <li><a href="https://support.microsoft.com/es-es/windows/eliminar-y-administrar-cookies" target="_blank" rel="noopener noreferrer" className="text-purple-600 hover:underline">Internet Explorer</a></li>
        <li><a href="https://support.apple.com/es-es/guide/safari/sfri11471/mac" target="_blank" rel="noopener noreferrer" className="text-purple-600 hover:underline">Safari</a></li>
      </ul>

      <h3 className="text-base font-bold text-slate-800">¿Qué ocurre si deshabilitas las cookies?</h3>
      <p>En caso de bloquear o no aceptar la instalación de cookies, es posible que ciertos servicios queden deshabilitados y la calidad de funcionamiento de la página web pueda disminuir.</p>

      <p className="text-xs text-slate-400 pt-4 border-t border-slate-100">Si continúas navegando después de haber sido informado sobre nuestra Política de Cookies, entendemos que aceptas la utilización de las mismas.</p>
    </div>
  );

  return (
    <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4" style={{ background: 'rgba(0,0,0,0.6)', backdropFilter: 'blur(4px)' }}>
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-2xl max-h-[85vh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between p-6 border-b border-slate-100" style={{ background: 'linear-gradient(135deg, #1e3a8a 0%, #7c3aed 100%)' }}>
          <div className="flex items-center gap-3">
            <div className="h-9 w-9 bg-white/20 rounded-xl flex items-center justify-center">
              <Shield className="h-5 w-5 text-white" />
            </div>
            <h2 className="text-lg font-bold text-white">{title}</h2>
          </div>
          <button onClick={onClose} className="h-8 w-8 rounded-full bg-white/20 hover:bg-white/30 flex items-center justify-center transition-colors">
            <X className="h-4 w-4 text-white" />
          </button>
        </div>
        {/* Body */}
        <div className="overflow-y-auto flex-1 p-6">
          {isPrivacy ? <PrivacyContent /> : <CookiesContent />}
        </div>
        {/* Footer */}
        <div className="p-4 border-t border-slate-100 flex justify-end">
          <Button onClick={onClose} className="bg-gradient-to-r from-blue-900 to-purple-600 hover:opacity-90 text-white rounded-full px-6">
            Entendido
          </Button>
        </div>
      </div>
    </div>
  );
}

// ─── BANNER PRINCIPAL ─────────────────────────────────────────────────────────

export default function CookieConsent() {
  const [visible, setVisible] = useState(false);
  const [showDetails, setShowDetails] = useState(false);
  const [modal, setModal] = useState(null); // 'privacy' | 'cookies' | null
  const [preferences, setPreferences] = useState({
    necessary: true,   // siempre activas
    analytics: true,
    marketing: true,
  });

  useEffect(() => {
    const consent = localStorage.getItem("skiflow_cookie_consent");
    if (!consent) {
      // Pequeño delay para que no aparezca al instante
      const t = setTimeout(() => setVisible(true), 800);
      return () => clearTimeout(t);
    }
  }, []);

  const saveConsent = (accepted) => {
    const data = {
      accepted,
      preferences: accepted ? preferences : { necessary: true, analytics: false, marketing: false },
      date: new Date().toISOString(),
    };
    localStorage.setItem("skiflow_cookie_consent", JSON.stringify(data));

    // Si rechaza analytics/marketing, desactivamos gtag
    if (!accepted || !data.preferences.analytics) {
      if (window.gtag) window.gtag('consent', 'update', { analytics_storage: 'denied', ad_storage: 'denied' });
    } else {
      if (window.gtag) window.gtag('consent', 'update', { analytics_storage: 'granted', ad_storage: data.preferences.marketing ? 'granted' : 'denied' });
    }

    setVisible(false);
  };

  if (!visible) return modal ? <PolicyModal type={modal} onClose={() => setModal(null)} /> : null;

  return (
    <>
      {modal && <PolicyModal type={modal} onClose={() => setModal(null)} />}

      {/* Banner */}
      <div
        className="fixed bottom-0 left-0 right-0 z-[9998] p-4"
        style={{ background: 'linear-gradient(to top, rgba(0,0,0,0.6) 0%, transparent 100%)', pointerEvents: 'none' }}
      >
        <div
          className="max-w-4xl mx-auto rounded-2xl shadow-2xl overflow-hidden"
          style={{ pointerEvents: 'auto', background: 'white', border: '1px solid rgba(124,58,237,0.15)' }}
        >
          {/* Franja superior degradado */}
          <div className="h-1" style={{ background: 'linear-gradient(135deg, #1e3a8a 0%, #7c3aed 50%, #ec4899 100%)' }} />

          <div className="p-5 sm:p-6">
            <div className="flex items-start gap-4">
              {/* Icono */}
              <div className="hidden sm:flex h-11 w-11 shrink-0 items-center justify-center rounded-xl" style={{ background: 'linear-gradient(135deg, #1e3a8a 0%, #7c3aed 100%)' }}>
                <Cookie className="h-5 w-5 text-white" />
              </div>

              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 mb-1">
                  <Cookie className="h-4 w-4 sm:hidden text-purple-600" />
                  <p className="font-bold text-slate-900 text-sm sm:text-base">Esta web utiliza cookies 🍪</p>
                </div>
                <p className="text-xs sm:text-sm text-slate-500 leading-relaxed">
                  Usamos cookies propias y de terceros para analizar el tráfico (Google Analytics), personalizar tu experiencia y mostrarte publicidad relevante.
                  Puedes aceptarlas todas, configurar tus preferencias o rechazarlas.{" "}
                  <button onClick={() => setModal('cookies')} className="text-purple-600 hover:text-purple-800 underline underline-offset-2 font-medium">Política de cookies</button>
                  {" · "}
                  <button onClick={() => setModal('privacy')} className="text-purple-600 hover:text-purple-800 underline underline-offset-2 font-medium">Privacidad</button>
                </p>

                {/* Preferencias desplegables */}
                {showDetails && (
                  <div className="mt-4 grid grid-cols-1 sm:grid-cols-3 gap-2">
                    {/* Necesarias */}
                    <label className="flex items-center gap-3 p-3 bg-slate-50 rounded-xl cursor-not-allowed">
                      <div className="h-5 w-9 bg-green-500 rounded-full relative flex-shrink-0">
                        <div className="absolute right-0.5 top-0.5 h-4 w-4 bg-white rounded-full shadow" />
                      </div>
                      <div>
                        <p className="text-xs font-semibold text-slate-700">Necesarias</p>
                        <p className="text-xs text-slate-400">Siempre activas</p>
                      </div>
                    </label>
                    {/* Analíticas */}
                    <label className="flex items-center gap-3 p-3 bg-slate-50 rounded-xl cursor-pointer">
                      <button
                        type="button"
                        onClick={() => setPreferences(p => ({ ...p, analytics: !p.analytics }))}
                        className={`h-5 w-9 rounded-full relative flex-shrink-0 transition-colors ${
                          preferences.analytics ? 'bg-purple-600' : 'bg-slate-300'
                        }`}
                      >
                        <div className={`absolute top-0.5 h-4 w-4 bg-white rounded-full shadow transition-all ${
                          preferences.analytics ? 'right-0.5' : 'left-0.5'
                        }`} />
                      </button>
                      <div>
                        <p className="text-xs font-semibold text-slate-700">Analíticas</p>
                        <p className="text-xs text-slate-400">Google Analytics</p>
                      </div>
                    </label>
                    {/* Marketing */}
                    <label className="flex items-center gap-3 p-3 bg-slate-50 rounded-xl cursor-pointer">
                      <button
                        type="button"
                        onClick={() => setPreferences(p => ({ ...p, marketing: !p.marketing }))}
                        className={`h-5 w-9 rounded-full relative flex-shrink-0 transition-colors ${
                          preferences.marketing ? 'bg-purple-600' : 'bg-slate-300'
                        }`}
                      >
                        <div className={`absolute top-0.5 h-4 w-4 bg-white rounded-full shadow transition-all ${
                          preferences.marketing ? 'right-0.5' : 'left-0.5'
                        }`} />
                      </button>
                      <div>
                        <p className="text-xs font-semibold text-slate-700">Marketing</p>
                        <p className="text-xs text-slate-400">Ads, Remarketing</p>
                      </div>
                    </label>
                  </div>
                )}
              </div>
            </div>

            {/* Botones */}
            <div className="flex flex-wrap items-center gap-2 mt-4">
              {/* Aceptar todas */}
              <button
                onClick={() => {
                  setPreferences({ necessary: true, analytics: true, marketing: true });
                  saveConsent(true);
                }}
                className="flex-1 sm:flex-none px-5 py-2.5 text-sm font-bold text-white rounded-xl transition-all hover:opacity-90"
                style={{ background: 'linear-gradient(135deg, #1e3a8a 0%, #7c3aed 50%, #ec4899 100%)' }}
              >
                Aceptar todas
              </button>

              {/* Guardar preferencias (solo si detail abierto) */}
              {showDetails && (
                <button
                  onClick={() => saveConsent(true)}
                  className="flex-1 sm:flex-none px-5 py-2.5 text-sm font-bold text-white bg-purple-600 hover:bg-purple-700 rounded-xl transition-colors"
                >
                  Guardar preferencias
                </button>
              )}

              {/* Configurar */}
              <button
                onClick={() => setShowDetails(!showDetails)}
                className="flex items-center gap-1.5 px-4 py-2.5 text-sm font-semibold text-slate-600 hover:text-slate-900 bg-slate-100 hover:bg-slate-200 rounded-xl transition-colors"
              >
                {showDetails ? <><ChevronUp className="h-4 w-4" /> Ocultar</> : <><ChevronDown className="h-4 w-4" /> Personalizar</>}
              </button>

              {/* Rechazar */}
              <button
                onClick={() => saveConsent(false)}
                className="ml-auto text-xs text-slate-400 hover:text-slate-600 transition-colors underline underline-offset-2"
              >
                Rechazar no esenciales
              </button>
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
