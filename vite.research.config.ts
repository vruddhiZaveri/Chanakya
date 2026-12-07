import {defineConfig} from 'vite';
import react from '@vitejs/plugin-react';
import {readFileSync} from 'node:fs';
export default defineConfig(({command})=>{
 // Never fall back to a port that may belong to another project.
 let target='http://127.0.0.1:0';
 try {
  const runtime=JSON.parse(readFileSync(new URL('./.chanakya-runtime.json',import.meta.url),'utf8'));
  if(runtime.application!=='Chanakya Local Backend'||!Number.isInteger(runtime.port)||runtime.port<1||runtime.port>65535)throw new Error('Invalid Chanakya runtime file');
  target=`http://127.0.0.1:${runtime.port}`;
 } catch(error) {
  if((error as NodeJS.ErrnoException).code!=='ENOENT')throw error;
  if(command==='serve')throw new Error('Start backend/.venv/Scripts/python.exe backend/scripts/run_local.py from the project root before starting Vite.');
 }
 const proxy={'/api':{target,changeOrigin:true,timeout:930000,proxyTimeout:930000}};
 return {plugins:[react()],server:{host:'127.0.0.1',port:5174,strictPort:true,allowedHosts:['terminal.local'],proxy},preview:{host:'127.0.0.1',port:5174,strictPort:true,proxy}};
});
