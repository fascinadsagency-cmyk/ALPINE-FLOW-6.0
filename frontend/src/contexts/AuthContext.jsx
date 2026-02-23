import { createContext, useContext, useState, useEffect } from "react";
import axios from "axios";
import { clearPersistedCart } from "@/hooks/useCartPersistence";

const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

const AuthContext = createContext(null);

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return context;
};

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(localStorage.getItem("token"));
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (token) {
      axios.defaults.headers.common["Authorization"] = `Bearer ${token}`;
      verifyToken();
    } else {
      setLoading(false);
    }
  }, [token]);

  const verifyToken = async () => {
    try {
      const response = await axios.get(`${API}/auth/me`);
      setUser(response.data);
    } catch (error) {
      console.error("Token verification failed:", error);
      logout();
    } finally {
      setLoading(false);
    }
  };

  const login = async (username, password) => {
    const response = await axios.post(`${API}/auth/login`, { username, password });
    const { access_token, user: userData } = response.data;
    
    localStorage.setItem("token", access_token);
    axios.defaults.headers.common["Authorization"] = `Bearer ${access_token}`;
    setToken(access_token);
    setUser(userData);
    
    return userData;
  };

  const register = async (email, password, storeName = null) => {
    const response = await axios.post(`${API}/auth/register`, { 
      email, 
      password,
      store_name: storeName 
    });
    const { access_token, user: userData } = response.data;
    
    localStorage.setItem("token", access_token);
    axios.defaults.headers.common["Authorization"] = `Bearer ${access_token}`;
    setToken(access_token);
    setUser(userData);
    
    return userData;
  };

  const logout = () => {
    localStorage.removeItem("token");
    localStorage.removeItem("super_admin_token");
    // Clean store-specific settings to prevent data leaking between stores
    localStorage.removeItem("company_logo");
    localStorage.removeItem("auto_print_enabled");
    localStorage.removeItem("quick_scan_mode");
    localStorage.removeItem("auto_print_on_payment");
    // Limpiar el carrito persistido al cerrar sesión
    clearPersistedCart();
    delete axios.defaults.headers.common["Authorization"];
    setToken(null);
    setUser(null);
  };

  const returnToSuperAdmin = () => {
    const superToken = localStorage.getItem("super_admin_token");
    if (superToken) {
      localStorage.setItem("token", superToken);
      localStorage.removeItem("super_admin_token");
      // Clear all store-specific data so it never bleeds into the super admin panel
      localStorage.removeItem("company_logo");
      localStorage.removeItem("auto_print_enabled");
      localStorage.removeItem("quick_scan_mode");
      localStorage.removeItem("auto_print_on_payment");
      window.location.href = "/tiendas";
    }
  };

  const isImpersonating = !!localStorage.getItem("super_admin_token");

  const updateUser = (userData) => {
    setUser(prev => ({ ...prev, ...userData }));
  };

  return (
    <AuthContext.Provider value={{ user, token, loading, login, register, logout, updateUser, returnToSuperAdmin, isImpersonating }}>
      {children}
    </AuthContext.Provider>
  );
};
