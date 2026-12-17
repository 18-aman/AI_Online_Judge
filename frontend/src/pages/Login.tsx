import { Summit } from "../Summit";
import { ArrowRight, Mail, LockKeyhole, UserRound, Eye, EyeOff } from "lucide-react";
import { API_URL } from "../api";
import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';

export default function Login() {
  const [isRegistering, setIsRegistering] = useState(false);
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState(() => new URLSearchParams(window.location.search).has('expired')
    ? 'Your session expired. Please sign in again.' : '');
  const [success, setSuccess] = useState('');
  const { login } = useAuth();
  const navigate = useNavigate();

  const [show, setShow] = useState(false);
  const [pending, setPending] = useState(false);
  const handleAuth = async (e: React.FormEvent) => {
    e.preventDefault();
    setPending(true);
    setError('');
    setSuccess('');

    try {
      if (isRegistering) {
        // Register User
        const res = await fetch(`${API_URL}/auth/register`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email, username, password })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(typeof data.detail==="string"?data.detail:data.detail?.[0]?.msg||"Registration failed");
        
        setSuccess('Registration successful! You can now log in.');
        setIsRegistering(false);
        setPassword('');
      } else {
        // Login User
        const formData = new URLSearchParams();
        formData.append('username', email);
        formData.append('password', password);

        const res = await fetch(`${API_URL}/auth/login`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
          body: formData.toString()
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Login failed');
        
        login(data.access_token, data.role);
        navigate(data.role === 'ADMIN' ? '/admin' : '/');
      }
    } catch (err: any) {
      setError(err.message);
    } finally {
      setPending(false);
    }
  };

  return <div className="auth">
    <div className="auth-art">
      <Summit/>
      <div className="auth-caption">
        <div className="brand"><img src="/assets/mark.svg" alt=""/>Online Judge</div>
        <h1>One problem<br/>at a time<span>.</span></h1>
        <p>Practice algorithms, compete in contests and prepare for your next interview.</p>
      </div>
    </div>
    <div className="auth-right"><div className="auth-form">
      <div className="brand"><img src="/assets/mark.svg" alt=""/>Online Judge</div>
      <h2>{isRegistering?"Create your account":"Welcome back"}</h2>
      <p>{isRegistering?"Start your first coding challenge.":"Sign in to continue your practice."}</p>
      <form onSubmit={handleAuth}>
        {isRegistering&&<label>Username<div><UserRound/><input value={username} placeholder="Your username" autoComplete="username" required onChange={e=>setUsername(e.target.value)}/></div></label>}
        <label>Email address<div><Mail/><input type="email" autoComplete="email" value={email} placeholder="you@example.com" required onChange={e=>setEmail(e.target.value)}/></div></label>
        <label>Password<div><LockKeyhole/><input type={show?"text":"password"} autoComplete={isRegistering?"new-password":"current-password"} value={password} placeholder={isRegistering?"At least 8 characters":"Enter your password"} minLength={isRegistering?8:undefined} required onChange={e=>setPassword(e.target.value)}/>
          <button type="button" aria-label={show?"Hide password":"Show password"} onClick={()=>setShow(!show)}>{show?<EyeOff/>:<Eye/>}</button></div></label>
        {error&&<p role="alert" className="text-rose-300">{error}</p>}
        {success&&<p role="status" className="text-emerald-300">{success}</p>}
        <button className="sun-button" disabled={pending}>{pending?"Please wait...":isRegistering?"Create account":"Sign in"} <ArrowRight/></button>
      </form>
      <p className="switch">{isRegistering?"Already have an account?":"New to Online Judge?"} <button disabled={pending} onClick={()=>{setIsRegistering(!isRegistering);setError("");setSuccess("");setShow(false);setPassword("");}}>{isRegistering?"Sign in":"Create account"}</button></p>
    </div></div>
  </div>;
}
