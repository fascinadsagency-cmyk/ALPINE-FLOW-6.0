import { useState, useEffect, useRef } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  MessageSquare,
  Mail,
  Headphones,
  Clock,
  CheckCircle2,
  Bot,
  Send,
  Trash2,
  ChevronDown,
  User,
  Loader2,
} from "lucide-react";
import axios from "axios";

const API = process.env.REACT_APP_BACKEND_URL;

function getToken() {
  return localStorage.getItem("token") || sessionStorage.getItem("token") || "";
}

export default function Support() {
  const [chatOpen, setChatOpen] = useState(false);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const messagesEndRef = useRef(null);
  const inputRef = useRef(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  useEffect(() => {
    if (chatOpen && messages.length === 0) {
      loadHistory();
    }
  }, [chatOpen]);

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  const loadHistory = async () => {
    setHistoryLoading(true);
    try {
      const res = await axios.get(`${API}/api/support-chat/history`, {
        headers: { Authorization: `Bearer ${getToken()}` },
      });
      setMessages(res.data.history || []);
    } catch (e) {
      console.error("Error loading chat history", e);
    } finally {
      setHistoryLoading(false);
    }
  };

  const handleOpenChat = () => {
    setChatOpen(true);
    setTimeout(() => inputRef.current?.focus(), 100);
  };

  const handleSend = async () => {
    const text = input.trim();
    if (!text || loading) return;

    const userMsg = { role: "user", content: text, timestamp: new Date().toISOString() };
    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);

    try {
      const res = await axios.post(
        `${API}/api/support-chat`,
        { message: text },
        { headers: { Authorization: `Bearer ${getToken()}` } }
      );
      setMessages(res.data.history || []);
    } catch (e) {
      const errMsg = e.response?.data?.detail || "Error al conectar con el asistente. Inténtalo de nuevo.";
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: errMsg, timestamp: new Date().toISOString(), isError: true },
      ]);
    } finally {
      setLoading(false);
      setTimeout(() => inputRef.current?.focus(), 100);
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleClearHistory = async () => {
    if (!window.confirm("¿Borrar toda la conversación?")) return;
    try {
      await axios.delete(`${API}/api/support-chat/history`, {
        headers: { Authorization: `Bearer ${getToken()}` },
      });
      setMessages([]);
    } catch (e) {
      console.error("Error clearing history", e);
    }
  };

  const handleWhatsAppClick = () => {
    window.open(`https://wa.me/34600000000`, "_blank");
  };

  const handleEmailClick = () => {
    window.location.href = "mailto:soporte@skiflowrental.com";
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 to-blue-50 p-6">
      <div className="max-w-4xl mx-auto space-y-8">

        {/* Header */}
        <div className="text-center">
          <div className="flex items-center justify-center gap-3 mb-3">
            <Headphones className="h-10 w-10 text-blue-600" />
            <h1 className="text-4xl font-bold text-slate-900">Soporte Técnico</h1>
          </div>
          <p className="text-lg text-slate-600">Estamos aquí para ayudarte con cualquier problema o duda</p>
        </div>

        {/* AI Chat CTA */}
        {!chatOpen ? (
          <Card
            className="border-2 border-indigo-300 bg-gradient-to-br from-indigo-50 to-blue-50 hover:shadow-xl transition-all duration-300 cursor-pointer group"
            onClick={handleOpenChat}
            data-testid="open-ai-chat-card"
          >
            <CardContent className="p-8">
              <div className="flex flex-col sm:flex-row items-center gap-6">
                <div className="p-5 bg-indigo-100 rounded-2xl group-hover:bg-indigo-200 transition-colors flex-shrink-0">
                  <Bot className="h-12 w-12 text-indigo-600" />
                </div>
                <div className="text-center sm:text-left flex-1">
                  <div className="flex items-center gap-2 justify-center sm:justify-start mb-1">
                    <span className="text-xs font-semibold bg-indigo-600 text-white px-2 py-0.5 rounded-full uppercase tracking-wide">Nuevo</span>
                    <span className="text-xs text-slate-500">Respuesta inmediata</span>
                  </div>
                  <h2 className="text-2xl font-bold text-slate-900 mb-2">Asistente Virtual SkiFlow</h2>
                  <p className="text-slate-600 leading-relaxed">
                    Resuelve tus dudas al instante con nuestro asistente inteligente. Conoce el software en profundidad y recuerda tus conversaciones anteriores.
                  </p>
                </div>
                <Button
                  size="lg"
                  className="bg-indigo-600 hover:bg-indigo-700 text-white px-8 py-6 text-lg rounded-xl flex-shrink-0 group-hover:scale-105 transition-transform"
                  data-testid="open-ai-chat-btn"
                  onClick={handleOpenChat}
                >
                  <MessageSquare className="h-5 w-5 mr-2" />
                  Iniciar Chat
                </Button>
              </div>
            </CardContent>
          </Card>
        ) : (
          /* ── CHAT INTERFACE ── */
          <Card className="border-2 border-indigo-300 shadow-xl" data-testid="chat-container">
            {/* Chat Header */}
            <div className="flex items-center justify-between px-5 py-4 border-b bg-gradient-to-r from-indigo-600 to-blue-600 rounded-t-xl">
              <div className="flex items-center gap-3">
                <div className="p-2 bg-white/20 rounded-lg">
                  <Bot className="h-6 w-6 text-white" />
                </div>
                <div>
                  <p className="font-semibold text-white text-sm">Asistente Virtual SkiFlow</p>
                  <div className="flex items-center gap-1.5">
                    <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                    <span className="text-xs text-indigo-100">En línea</span>
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={handleClearHistory}
                  className="p-2 text-white/70 hover:text-white hover:bg-white/10 rounded-lg transition-colors"
                  title="Borrar conversación"
                  data-testid="clear-chat-btn"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
                <button
                  onClick={() => setChatOpen(false)}
                  className="p-2 text-white/70 hover:text-white hover:bg-white/10 rounded-lg transition-colors"
                  title="Cerrar chat"
                  data-testid="close-chat-btn"
                >
                  <ChevronDown className="h-5 w-5" />
                </button>
              </div>
            </div>

            {/* Messages area */}
            <div className="h-[420px] overflow-y-auto p-5 space-y-4 bg-slate-50" data-testid="chat-messages">
              {historyLoading ? (
                <div className="flex justify-center items-center h-full">
                  <Loader2 className="h-6 w-6 animate-spin text-indigo-400" />
                </div>
              ) : messages.length === 0 ? (
                <div className="flex flex-col items-center justify-center h-full text-center space-y-3">
                  <div className="p-4 bg-indigo-100 rounded-full">
                    <Bot className="h-10 w-10 text-indigo-500" />
                  </div>
                  <p className="text-slate-700 font-medium">¡Hola! Soy el asistente de SkiFlow.</p>
                  <p className="text-slate-500 text-sm max-w-xs">Pregúntame cualquier duda sobre el software: alquileres, inventario, facturación, configuración...</p>
                  <div className="flex flex-wrap gap-2 mt-2 justify-center">
                    {["¿Cómo creo un alquiler?", "¿Cómo importo artículos?", "¿Cómo genero una factura?"].map((q) => (
                      <button
                        key={q}
                        onClick={() => { setInput(q); setTimeout(() => inputRef.current?.focus(), 50); }}
                        className="text-xs bg-white border border-indigo-200 text-indigo-700 px-3 py-1.5 rounded-full hover:bg-indigo-50 transition-colors"
                        data-testid="quick-question-btn"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                messages.map((msg, idx) => (
                  <div key={idx} className={`flex gap-3 ${msg.role === "user" ? "flex-row-reverse" : "flex-row"}`}>
                    <div className={`flex-shrink-0 w-8 h-8 rounded-full flex items-center justify-center ${msg.role === "user" ? "bg-indigo-600" : "bg-white border border-indigo-200"}`}>
                      {msg.role === "user"
                        ? <User className="h-4 w-4 text-white" />
                        : <Bot className="h-4 w-4 text-indigo-600" />}
                    </div>
                    <div className={`max-w-[78%] px-4 py-3 rounded-2xl text-sm leading-relaxed whitespace-pre-wrap ${
                      msg.role === "user"
                        ? "bg-indigo-600 text-white rounded-tr-sm"
                        : msg.isError
                          ? "bg-red-50 border border-red-200 text-red-700 rounded-tl-sm"
                          : "bg-white border border-slate-200 text-slate-800 rounded-tl-sm shadow-sm"
                    }`}>
                      {msg.content}
                    </div>
                  </div>
                ))
              )}

              {/* Typing indicator */}
              {loading && (
                <div className="flex gap-3 flex-row">
                  <div className="flex-shrink-0 w-8 h-8 rounded-full flex items-center justify-center bg-white border border-indigo-200">
                    <Bot className="h-4 w-4 text-indigo-600" />
                  </div>
                  <div className="bg-white border border-slate-200 shadow-sm px-4 py-3 rounded-2xl rounded-tl-sm flex items-center gap-1.5" data-testid="typing-indicator">
                    <span className="w-2 h-2 bg-indigo-400 rounded-full animate-bounce" style={{ animationDelay: "0ms" }} />
                    <span className="w-2 h-2 bg-indigo-400 rounded-full animate-bounce" style={{ animationDelay: "150ms" }} />
                    <span className="w-2 h-2 bg-indigo-400 rounded-full animate-bounce" style={{ animationDelay: "300ms" }} />
                  </div>
                </div>
              )}
              <div ref={messagesEndRef} />
            </div>

            {/* Input area */}
            <div className="p-4 border-t bg-white rounded-b-xl">
              <div className="flex gap-2">
                <Input
                  ref={inputRef}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={handleKeyDown}
                  placeholder="Escribe tu pregunta..."
                  disabled={loading}
                  className="flex-1 rounded-xl border-slate-200 focus:border-indigo-400"
                  data-testid="chat-input"
                />
                <Button
                  onClick={handleSend}
                  disabled={loading || !input.trim()}
                  className="bg-indigo-600 hover:bg-indigo-700 rounded-xl px-4"
                  data-testid="chat-send-btn"
                >
                  {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
                </Button>
              </div>
              <p className="text-xs text-slate-400 mt-2 text-center">Pulsa Enter para enviar · El asistente puede cometer errores</p>
            </div>
          </Card>
        )}

        {/* Human Support Cards */}
        <div className="grid md:grid-cols-2 gap-6">
          <Card className="hover:shadow-xl transition-all duration-300 border-2 border-emerald-200 hover:border-emerald-400 group">
            <CardContent className="p-8 text-center">
              <div className="mb-5 flex justify-center">
                <div className="p-5 bg-emerald-500/20 rounded-full group-hover:bg-emerald-200 transition-colors">
                  <MessageSquare className="h-10 w-10 text-emerald-600" />
                </div>
              </div>
              <h2 className="text-xl font-bold text-slate-900 mb-2">Chat con Soporte Humano</h2>
              <p className="text-slate-600 mb-5 text-sm leading-relaxed">
                Chatea directamente con nuestro equipo técnico por WhatsApp para casos complejos.
              </p>
              <Button
                onClick={handleWhatsAppClick}
                className="w-full bg-emerald-600 hover:bg-emerald-700 group-hover:scale-105 transition-transform"
                data-testid="whatsapp-btn"
              >
                <MessageSquare className="h-4 w-4 mr-2" />
                Abrir WhatsApp
              </Button>
              <div className="mt-3 flex items-center justify-center gap-2 text-xs text-slate-500">
                <Clock className="h-3.5 w-3.5" />
                <span>Respuesta típica: 5-10 minutos</span>
              </div>
            </CardContent>
          </Card>

          <Card className="hover:shadow-xl transition-all duration-300 border-2 border-blue-200 hover:border-blue-400 group">
            <CardContent className="p-8 text-center">
              <div className="mb-5 flex justify-center">
                <div className="p-5 bg-blue-500/20 rounded-full group-hover:bg-blue-200 transition-colors">
                  <Mail className="h-10 w-10 text-blue-600" />
                </div>
              </div>
              <h2 className="text-xl font-bold text-slate-900 mb-2">Enviar por Email</h2>
              <p className="text-slate-600 mb-5 text-sm leading-relaxed">
                Envíanos un correo con los detalles de tu consulta o incidencia.
              </p>
              <Button
                onClick={handleEmailClick}
                className="w-full bg-blue-600 hover:bg-blue-700 group-hover:scale-105 transition-transform"
                data-testid="email-btn"
              >
                <Mail className="h-4 w-4 mr-2" />
                Enviar Email
              </Button>
              <div className="mt-3 flex items-center justify-center gap-2 text-xs text-slate-500">
                <Clock className="h-3.5 w-3.5" />
                <span>Respuesta típica: 2-4 horas</span>
              </div>
            </CardContent>
          </Card>
        </div>

        {/* What's included */}
        <Card className="bg-white/80 backdrop-blur">
          <CardContent className="p-6">
            <h3 className="text-base font-semibold text-slate-900 mb-4 flex items-center gap-2">
              <CheckCircle2 className="h-5 w-5 text-emerald-600" />
              ¿Qué incluye nuestro soporte?
            </h3>
            <ul className="grid sm:grid-cols-2 gap-3 text-slate-600 text-sm">
              {[
                "Asistencia técnica para cualquier problema o error",
                "Ayuda con la configuración y personalización del sistema",
                "Guía para resolver dudas sobre funcionalidades",
                "Sugerencias de mejora y optimización de tu operativa",
              ].map((item) => (
                <li key={item} className="flex items-start gap-2">
                  <CheckCircle2 className="h-4 w-4 text-emerald-600 flex-shrink-0 mt-0.5" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>

      </div>
    </div>
  );
}
