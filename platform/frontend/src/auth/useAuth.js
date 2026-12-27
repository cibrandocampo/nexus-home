import { createContext, useContext } from 'react';

export const AuthContext = createContext(null);

// { user, status, loggedOut, isNew, loginStart, loginVerify, setUp, choosePassword, updateProfile, changePassword,
// savePin, sendPinCode, markPin, logout } — see AuthProvider.
export function useAuth() {
  return useContext(AuthContext);
}
