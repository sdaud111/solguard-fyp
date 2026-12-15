import { createContext, useContext } from "react";

const AuthContext = createContext(undefined);

export function AuthProvider({ children }) {
  const user = null;

  return (
    <AuthContext.Provider value={{ user }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);

  if (context === undefined) {
    throw new Error("useAuth must be used inside AuthProvider");
  }

  return context;
}