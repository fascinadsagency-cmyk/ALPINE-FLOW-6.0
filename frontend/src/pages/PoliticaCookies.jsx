import { useNavigate } from "react-router-dom";
import { ArrowLeft } from "lucide-react";

const NAV_GRADIENT = "linear-gradient(135deg, #1e3a8a 0%, #7c3aed 50%, #ec4899 100%)";

export default function PoliticaCookies() {
  const navigate = useNavigate();
  return (
    <div className="min-h-screen bg-slate-50">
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

      <main className="max-w-4xl mx-auto px-4 sm:px-6 py-12 sm:py-16">
        <div className="bg-white rounded-2xl shadow-sm border border-slate-100 p-8 sm:p-12">
          <div className="mb-10 pb-8 border-b border-slate-100">
            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-semibold text-purple-700 bg-purple-50 mb-4">
              RGPD · Legal
            </div>
            <h1 className="text-3xl sm:text-4xl font-black text-slate-900 mb-3" style={{ fontFamily: "Plus Jakarta Sans" }}>
              Política de Cookies
            </h1>
            <p className="text-slate-500 text-sm">Última actualización: enero de 2025 · FASCINADS SOLUCIONES SL</p>
          </div>

          <div className="space-y-8 text-slate-600 leading-relaxed text-sm sm:text-base">

            <p>
              Estos portales (<a href="https://fascinads.com" target="_blank" rel="noopener noreferrer" className="text-purple-600 hover:underline">https://fascinads.com</a> y{" "}
              <a href="https://skiflowrental.com" target="_blank" rel="noopener noreferrer" className="text-purple-600 hover:underline">https://skiflowrental.com</a>), al igual que la mayoría de portales en Internet, usan cookies para mejorar la experiencia de navegación del usuario. Las cookies personalizan los servicios que ofrecen los sitios web, ofreciendo a cada usuario información que puede ser de su interés, en atención al uso que realiza de estas webs.
            </p>

            <section>
              <h2 className="text-lg sm:text-xl font-bold text-slate-900 mb-3">¿Qué son las cookies?</h2>
              <p>Las cookies son pequeños archivos que algunas plataformas, como las páginas web, pueden instalar en su ordenador, smartphone, tableta o televisión conectada, al acceder a las mismas. Sus funciones pueden ser muy variadas: almacenar sus preferencias de navegación, recopilar información estadística, permitir ciertas funcionalidades técnicas, almacenar y recuperar información sobre los hábitos de navegación o preferencias de un usuario o de su equipo hasta el punto, en ocasiones, dependiendo de la información que contengan y de la forma en que utilice su equipo, de poder reconocerlo. Una cookie se almacena en un ordenador para personalizar y facilitar al máximo la navegación del usuario. Las cookies se asocian únicamente a un usuario y su ordenador y no proporcionan referencias que permitan deducir datos personales del usuario.</p>
            </section>

            <section>
              <h2 className="text-lg sm:text-xl font-bold text-slate-900 mb-3">¿Por qué son importantes?</h2>
              <p>Las cookies son útiles por varios motivos. Desde un punto de vista técnico, permiten que las páginas web funcionen de forma más ágil y adaptada a las preferencias del usuario como por ejemplo, almacenar su idioma o la moneda de su país. Además, ayudan a los responsables de los sitios web a mejorar los servicios que ofrecen, gracias a la información estadística que recogen a través de ellas. Finalmente, sirven para hacer más eficiente la publicidad que le mostramos, gracias a la cual le podemos ofrecer servicios de forma gratuita.</p>
            </section>

            <section>
              <h2 className="text-lg sm:text-xl font-bold text-slate-900 mb-4">¿Cómo utilizamos las cookies?</h2>
              <p className="mb-4">Navegar por estas webs supone que se puedan instalar los siguientes tipos de cookies:</p>
              <div className="space-y-4">
                {[
                  { title: "Cookies de mejora del rendimiento", desc: "Este tipo de cookies conserva sus preferencias para ciertas herramientas o servicios para que no tenga que reconfigurarlos cada vez que visita nuestros portales y, en algunos casos, pueden ser aportadas por terceros. Algunos ejemplos: ajuste del volumen de los reproductores audiovisuales, preferencias de ordenación de artículos o velocidades de reproducción de vídeo compatibles." },
                  { title: "Cookies de análisis estadístico", desc: "Son aquellas que, bien tratadas por nosotros o por terceros, permiten cuantificar el número de visitantes y analizar estadísticamente la utilización que hacen los usuarios de nuestros servicios. Estas cookies no irán asociadas a ningún dato de carácter personal que pueda identificar al usuario." },
                  { title: "Cookies de geolocalización", desc: "Estas cookies son usadas por programas que intentan localizar geográficamente la situación del ordenador, smartphone, tableta o televisión conectada, para de manera totalmente anónima ofrecerle contenidos y servicios más adecuados." },
                  { title: "Cookies de registro", desc: "Son cookies que le identifican como usuario registrado e indican cuándo usted se ha identificado en las webs. Estas cookies son utilizadas para identificar su cuenta de usuario y sus servicios asociados, facilitando así su navegación." },
                  { title: "Cookies publicitarias", desc: "Son aquéllas que, bien tratadas por nosotros o por terceros, permiten gestionar eficazmente los espacios publicitarios de nuestros sitios web, adecuando el contenido del anuncio al contenido del servicio solicitado o al uso que realice de nuestras páginas web." },
                  { title: "Otras cookies de terceros", desc: "En algunas de nuestras páginas se pueden instalar cookies de terceros que permitan gestionar y mejorar los servicios que éstos ofrecen. Un ejemplo de este uso son los enlaces a las redes sociales que permiten compartir nuestros contenidos." },
                ].map(({ title, desc }) => (
                  <div key={title} className="p-4 bg-slate-50 rounded-xl border border-slate-100">
                    <p className="font-semibold text-slate-800 mb-1">{title}</p>
                    <p className="text-slate-600 text-sm">{desc}</p>
                  </div>
                ))}
              </div>
            </section>

            <section>
              <h2 className="text-lg sm:text-xl font-bold text-slate-900 mb-3">Cookies de terceros y redes sociales</h2>
              <p className="mb-4">
                Estas webs utilizan <strong>Google Analytics</strong> para analizar el uso que hacen los usuarios de los sitios web y mejorar la usabilidad de los mismos, pero en ningún caso se asocian a datos que pudieran llegar a identificar al usuario.
              </p>
              <p className="mb-4">
                FASCINADS SOLUCIONES SL es usuario de la plataforma WordPress (Automattic, Inc.). Los usos de sus cookies nunca están bajo control del responsable de la web y pueden cambiar en cualquier momento.
              </p>
              <p className="mb-3">Las cookies de redes sociales pueden almacenarse en su navegador mientras navega por nuestros sitios. Información sobre las cookies de:</p>
              <ul className="space-y-2 pl-4">
                {["Facebook", "Twitter", "Instagram", "LinkedIn", "YouTube"].map(red => (
                  <li key={red} className="flex items-center gap-2 text-slate-600">
                    <span className="h-1.5 w-1.5 rounded-full bg-purple-500 flex-shrink-0" />
                    {red} — consulta su política de cookies en su sitio oficial.
                  </li>
                ))}
              </ul>
            </section>

            <section>
              <h2 className="text-lg sm:text-xl font-bold text-slate-900 mb-3">Remarketing</h2>
              <p>Llevamos a cabo acciones de remarketing mediante <strong>Google AdWords</strong> y <strong>Facebook Ads</strong>, que utilizan las cookies para ayudarnos a ofrecer anuncios en línea específicos basados en visitas anteriores a nuestros sitios web. Estas cookies no contienen información que pueda identificarle personalmente. Puedes inhabilitar el uso de cookies a través de la Configuración de anuncios de Google o de la Network Advertising Initiative.</p>
            </section>

            <section>
              <h2 className="text-lg sm:text-xl font-bold text-slate-900 mb-3">¿Cómo puedo configurar mis preferencias?</h2>
              <p className="mb-4">Puedes permitir, bloquear o eliminar las cookies instaladas en tu equipo mediante la configuración de las opciones de tu navegador de internet:</p>
              <ul className="space-y-2 pl-4">
                {[
                  { name: "Google Chrome", url: "https://support.google.com/chrome/answer/95647" },
                  { name: "Mozilla Firefox", url: "https://support.mozilla.org/es/kb/habilitar-y-deshabilitar-cookies" },
                  { name: "Internet Explorer", url: "https://support.microsoft.com/es-es/windows/eliminar-y-administrar-cookies" },
                  { name: "Safari", url: "https://support.apple.com/es-es/guide/safari/sfri11471/mac" },
                  { name: "Safari para iOS", url: "https://support.apple.com/es-es/HT201265" },
                ].map(({ name, url }) => (
                  <li key={name} className="flex items-center gap-2">
                    <span className="h-1.5 w-1.5 rounded-full bg-purple-500 flex-shrink-0" />
                    <a href={url} target="_blank" rel="noopener noreferrer" className="text-purple-600 hover:underline">{name}</a>
                  </li>
                ))}
              </ul>
            </section>

            <section>
              <h2 className="text-lg sm:text-xl font-bold text-slate-900 mb-3">¿Qué ocurre si se deshabilitan las cookies?</h2>
              <p>En el caso de bloquear o no aceptar la instalación de cookies es posible que ciertos servicios ofrecidos por nuestros sitios web que necesitan su uso queden deshabilitados y no estén disponibles para usted. Es posible también que la calidad de funcionamiento de la página web pueda disminuir.</p>
            </section>

            <section className="p-5 bg-purple-50 rounded-xl border border-purple-100">
              <h2 className="text-lg font-bold text-slate-900 mb-2">Aceptación de cookies</h2>
              <p className="text-slate-600 text-sm">Si usted sigue navegando después de haberle informado sobre nuestra Política de cookies entendemos que acepta la utilización de las mismas. Al acceder a estos sitios web por primera vez, verá una ventana donde se le informa de la utilización de las cookies y donde puede consultar esta política. El consentimiento del uso de las cookies de estas empresas está ligado a la navegación por este sitio web.</p>
            </section>

          </div>
        </div>
      </main>

      <footer className="border-t border-slate-200 py-8 mt-8">
        <div className="max-w-4xl mx-auto px-4 flex flex-col sm:flex-row items-center justify-between gap-4 text-sm text-slate-400">
          <p>&copy; 2026 SkiFlow Rental · FASCINADS SOLUCIONES SL · B70880182</p>
          <div className="flex gap-4">
            <a href="/politica-privacidad" className="hover:text-slate-600 transition-colors">Privacidad</a>
            <a href="/politica-cookies" className="hover:text-slate-600 transition-colors">Cookies</a>
          </div>
        </div>
      </footer>
    </div>
  );
}
