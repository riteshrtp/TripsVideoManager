import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import axios from 'axios';
import {
  Alert, Box, Button, Checkbox, Chip, Dialog, DialogActions, DialogContent,
  DialogTitle, Divider, Drawer, FormControl, FormControlLabel, IconButton,
  InputAdornment, LinearProgress, MenuItem, Paper, Select, Snackbar, Stack,
  TextField, Tooltip, Typography,
} from '@mui/material';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip as ChartTooltip, XAxis } from 'recharts';
import FolderOpenRoundedIcon from '@mui/icons-material/FolderOpenRounded';
import PlayArrowRoundedIcon from '@mui/icons-material/PlayArrowRounded';
import VideoLibraryRoundedIcon from '@mui/icons-material/VideoLibraryRounded';
import MovieCreationRoundedIcon from '@mui/icons-material/MovieCreationRounded';
import ContentCopyRoundedIcon from '@mui/icons-material/ContentCopyRounded';
import AutoAwesomeRoundedIcon from '@mui/icons-material/AutoAwesomeRounded';
import MemoryRoundedIcon from '@mui/icons-material/MemoryRounded';
import StorageRoundedIcon from '@mui/icons-material/StorageRounded';
import AccessTimeRoundedIcon from '@mui/icons-material/AccessTimeRounded';
import CheckCircleRoundedIcon from '@mui/icons-material/CheckCircleRounded';
import ErrorOutlineRoundedIcon from '@mui/icons-material/ErrorOutlineRounded';
import RefreshRoundedIcon from '@mui/icons-material/RefreshRounded';
import CloseRoundedIcon from '@mui/icons-material/CloseRounded';
import HistoryRoundedIcon from '@mui/icons-material/HistoryRounded';
import SettingsRoundedIcon from '@mui/icons-material/SettingsRounded';
import WarningAmberRoundedIcon from '@mui/icons-material/WarningAmberRounded';
import LightModeRoundedIcon from '@mui/icons-material/LightModeRounded';
import DarkModeRoundedIcon from '@mui/icons-material/DarkModeRounded';

type ThemeMode = 'light'|'dark';
type Settings = { source:string; destination:string; workflow:'curate'|'compile'|'both_workflows'; target:'main'|'backup'|'both'; quality:'4k'|'1080p'|'original'; openAfter:boolean; theme:ThemeMode };
type ScanStats = { fileCount:number; videoCandidates:number; readableVideos:number; unreadableVideos:number; sourceBytes:number; videoBytes:number; totalDuration:number; averageDuration:number; longestDuration:number; averageFps:number; codecCounts:Record<string,number>; resolutionCounts:Record<string,number> };
type PlanSummary = { channel:string; channelFolder:string; setCount:number; clipAssignments:number; plannedDuration:number; overLimitSets:number };
type ScanSummary = { source:string; destination:string; scannedAt:number; stats:ScanStats; freeSpace:number; planSummary:PlanSummary[]; exceptionCount:number; exceptions:{type:string;name:string;path:string;message:string;duration?:number;channels?:string[]}[]; exceptionsTruncated:boolean };
type ScanProgress = { stage:string; stageLabel:string; filesDiscovered:number; scannedBytes:number; totalBytes:number; videoCandidates:number; filesProbed:number; readableVideos:number; unreadableVideos:number; percent:number|null; elapsedSeconds:number; etaSeconds:number|null; currentPath:string };
type JobProgress = { stage:string; setsCompleted:number; setsTotal:number; filesCopied:number; filesToCopy:number; copyBytes:number; copyBytesTotal:number; copyPercent:number; copySpeedBytesPerSecond:number; currentFileBytes:number; currentFileSize:number; currentFileRemainingSeconds?:number|null; currentFileEtaSeconds?:number|null; encodeClipsCompleted:number; encodeClipsTotal:number; encodeVideoSecondsDone:number; encodeVideoSecondsTotal:number; encodePercent:number; encodeCurrentPercent:number; encodedBytes:number; failed:number; elapsedSeconds:number; etaSeconds:number|null; currentFile:string; currentSet:string; filesDiscovered?:number; currentPath?:string };
type CleanupProgress = {stage:string;stageLabel:string;itemsTotal:number;itemsDone:number;filesIndexed:number;bytesIndexed:number;bytesTotal:number|null;bytesMoved:number;percent:number|null;elapsedSeconds:number;currentPath:string};
type CleanupJob = {id:string;status:string;progress:CleanupProgress;result?:{mode:string;archivePath:string;itemsTotal:number;itemsDone:number;filesIndexed:number;bytesMoved:number;errorCount:number;errors:{path:string;message:string}[]};error?:string};
type Job = { id:string; status:string; operation:string; progress:JobProgress; result?:{runFolder?:string;outputCount?:number;outputsTruncated?:boolean;errors?:{file?:string;set?:string;error:string}[];errorsTruncated?:boolean;errorCount?:number}; error?:string };
type NetworkUrl = {interface:string;ip:string;url:string};
type ConnectedClient = {deviceId:string;name:string;ip:string;lastSeen:number};
type TripProfile = {id:string;name:string;settings:Settings;updatedAt:string};
type BlockedClient = {deviceId:string;name:string};
const API='/api';
const defaults:Settings={source:'',destination:'',workflow:'curate',target:'main',quality:'1080p',openAfter:false,theme:'light'};
const duration=(value:number)=>{const s=Math.max(0,Math.floor(value||0));const h=Math.floor(s/3600),m=Math.floor((s%3600)/60),r=s%60;return h?`${h}h ${String(m).padStart(2,'0')}m ${String(r).padStart(2,'0')}s`:`${m}m ${String(r).padStart(2,'0')}s`};
const bytes=(value:number)=>{if(!value)return '0 B';const units=['B','KB','MB','GB','TB','PB'];let n=value,i=0;while(n>=1024&&i<units.length-1){n/=1024;i++}return `${n.toFixed(i?1:0)} ${units[i]}`};
const elapsed=(value:number)=>{const n=Math.max(0,Math.floor(value||0));const h=Math.floor(n/3600),m=Math.floor((n%3600)/60),s=n%60;return h?`${h}h ${m}m ${s}s`:m?`${m}m ${s}s`:`${s}s`};
const pct=(n:number)=>`${Math.max(0,Math.min(100,Math.round(n||0)))}%`;
const dashboardClientId=()=>{const key='tvmDashboardClientId';let id=localStorage.getItem(key);if(!id){id=`${Date.now().toString(36)}-${Math.random().toString(36).slice(2,10)}`;localStorage.setItem(key,id)}return id};
const dashboardDeviceName=(id:string)=>{const ua=navigator.userAgent;const device=/iPhone/i.test(ua)?'iPhone':/iPad/i.test(ua)?'iPad':/Android/i.test(ua)?(/Mobile/i.test(ua)?'Android phone':'Android tablet'):/Macintosh|Mac OS/i.test(ua)?'Mac':/Windows/i.test(ua)?'Windows PC':/Linux/i.test(ua)?'Linux PC':'Device';const browser=/Edg\//i.test(ua)?'Edge':/Firefox\//i.test(ua)?'Firefox':/Chrome\//i.test(ua)?'Chrome':/Safari\//i.test(ua)?'Safari':'Browser';return `${device} · ${browser} · ${id.slice(-4)}`};

export default function App({onThemeChange}:{onThemeChange:(theme:ThemeMode)=>void}){
  const [settings,setSettings]=useState<Settings>(defaults);
  const [settingsLoaded,setSettingsLoaded]=useState(false);
  const [scan,setScan]=useState<ScanSummary|null>(null);
  const [scanId,setScanId]=useState('');
  const [scanTaskId,setScanTaskId]=useState('');
  const [scanProgress,setScanProgress]=useState<ScanProgress|null>(null);
  const [busy,setBusy]=useState(false);
  const [job,setJob]=useState<Job|null>(null);
  const [history,setHistory]=useState<any[]>([]);
  const [metrics,setMetrics]=useState<any>({cpu:0,memoryUsed:0,memoryTotal:0,memoryPercent:0});
  const [cpuTrail,setCpuTrail]=useState<{t:string;cpu:number}[]>([]);
  const [toast,setToast]=useState('');
  const [preview,setPreview]=useState(false);
  const [exceptionsOpen,setExceptionsOpen]=useState(false);
  const [side,setSide]=useState<'history'|'settings'|null>(null);
  const [health,setHealth]=useState<any>(null);
  const [sourceSize,setSourceSize]=useState(0);
  const [destinationFree,setDestinationFree]=useState(0);
  const [pickerBusy,setPickerBusy]=useState<'source'|'destination'|''>('');
  const [destinationReview,setDestinationReview]=useState<any>(null);
  const [cleanupTaskId,setCleanupTaskId]=useState('');
  const [cleanupJob,setCleanupJob]=useState<CleanupJob|null>(null);
  const [networkUrls,setNetworkUrls]=useState<NetworkUrl[]>([]);
  const [clients,setClients]=useState<ConnectedClient[]>([]);
  const [profiles,setProfiles]=useState<TripProfile[]>([]);
  const [blockedClients,setBlockedClients]=useState<BlockedClient[]>([]);
  const [pinEnabled,setPinEnabled]=useState(false);
  const [profileName,setProfileName]=useState('');
  const [selectedProfileId,setSelectedProfileId]=useState('');
  const [clientId]=useState(dashboardClientId);
  const checkedDestination=useRef<string|null>(null);
  const trackedScanSettings=useRef<string|null>(null);
  const trackedSource=useRef<string|null>(null);
  const remoteAccess=!['localhost','127.0.0.1','::1'].includes(window.location.hostname);
  axios.defaults.headers.common['x-dashboard-device-id']=clientId;
  const savedAccessToken=localStorage.getItem('tvmAccessToken');if(savedAccessToken)axios.defaults.headers.common['x-app-token']=savedAccessToken;

  const patchSettings=(updates:Partial<Settings>)=>{setSettings(old=>({...old,...updates}));if(updates.theme)onThemeChange(updates.theme)};
  const saveProfile=async(name=profileName)=>{try{const {data}=await axios.post(`${API}/profiles`,{name,settings});setProfiles(old=>[...old.filter(p=>p.id!==data.id&&p.name!==data.name),data].sort((a,b)=>a.name.localeCompare(b.name)));setSelectedProfileId(data.id);setToast(`Saved profile “${data.name}”.`)}catch(error:any){setToast(error.response?.data?.detail||'Could not save trip profile.')}};
  const deleteProfile=async()=>{if(!selectedProfileId)return;try{await axios.delete(`${API}/profiles/${selectedProfileId}`);setProfiles(old=>old.filter(p=>p.id!==selectedProfileId));setSelectedProfileId('');setToast('Trip profile deleted.')}catch(error:any){setToast(error.response?.data?.detail||'Could not delete trip profile.')}};
  const renameClient=async(client:ConnectedClient)=>{const name=window.prompt('Rename this device',client.name);if(!name?.trim())return;try{await axios.patch(`${API}/clients/${client.deviceId}`,{name:name.trim()});setClients(old=>old.map(item=>item.deviceId===client.deviceId?{...item,name:name.trim()}:item))}catch(error:any){setToast(error.response?.data?.detail||'Could not rename device.')}};
  const disconnectClient=async(client:ConnectedClient)=>{try{await axios.post(`${API}/clients/${client.deviceId}/disconnect`);setClients(old=>old.filter(item=>item.deviceId!==client.deviceId));setBlockedClients(old=>[...old.filter(item=>item.deviceId!==client.deviceId),{deviceId:client.deviceId,name:client.name}])}catch(error:any){setToast(error.response?.data?.detail||'Could not disconnect device.')}};
  const reconnectClient=async(client:BlockedClient)=>{try{await axios.post(`${API}/clients/${client.deviceId}/reconnect`);setBlockedClients(old=>old.filter(item=>item.deviceId!==client.deviceId));setToast(`${client.name} can reconnect.`)}catch(error:any){setToast(error.response?.data?.detail||'Could not reconnect device.')}};
  const managePin=async()=>{if(pinEnabled){if(!window.confirm('Disable the dashboard access PIN?'))return;try{await axios.post(`${API}/security/clear`);localStorage.removeItem('tvmAccessToken');delete axios.defaults.headers.common['x-app-token'];setPinEnabled(false);setToast('Dashboard PIN disabled.')}catch(error:any){setToast(error.response?.data?.detail||'Could not disable PIN.')}return}if(remoteAccess){setToast('Enable the first PIN from the host computer.');return}const pin=window.prompt('Set a 4–32 digit dashboard PIN');if(!pin)return;try{const {data}=await axios.post(`${API}/security/set-pin`,{pin});localStorage.setItem('tvmAccessToken',data.token);axios.defaults.headers.common['x-app-token']=data.token;setPinEnabled(true);setToast('Dashboard PIN enabled. Other devices will need it to connect.')}catch(error:any){setToast(error.response?.data?.detail||'Could not enable PIN.')}};
  const loadHistory=useCallback(async()=>{try{const {data}=await axios.get(`${API}/history`);setHistory(data)}catch{}},[]);
  const loadDashboard=useCallback(async()=>{
    try{
      const {data:security}=await axios.get(`${API}/security/status`);setPinEnabled(security.pinEnabled);
      let response;
      if(security.pinEnabled){
        try{response=await axios.get(`${API}/dashboard`)}catch(error:any){if(error.response?.status!==401)throw error;const pin=window.prompt('Enter the dashboard access PIN');if(!pin)throw error;const unlocked=await axios.post(`${API}/security/unlock`,{pin});localStorage.setItem('tvmAccessToken',unlocked.data.token);axios.defaults.headers.common['x-app-token']=unlocked.data.token;response=await axios.get(`${API}/dashboard`) }
      }else response=await axios.get(`${API}/dashboard`);
      const {data}=response;
      const savedSettings:Settings={...defaults,...data.settings,theme:data.settings?.theme==='dark'?'dark':'light'};
      setSettings(savedSettings);onThemeChange(savedSettings.theme);setHistory(data.history||[]);setHealth(data.health||{ok:false});setNetworkUrls(data.networkUrls||[]);setProfiles(data.profiles||[]);setBlockedClients(data.blockedClients||[]);
      if(data.scan){
        setScanProgress(data.scan.progress||null);
        if(['queued','running','cancelling'].includes(data.scan.status)){setScanTaskId(data.scan.id);setBusy(true)}
        else if(data.scan.status==='completed'&&data.scan.source===savedSettings.source&&data.scan.destination===savedSettings.destination&&data.scan.target===savedSettings.target){setScan(data.scan.summary);setScanId(data.scan.id);setSourceSize(data.scan.summary?.stats?.sourceBytes||0)}
      }
      if(data.job)setJob(data.job);
      if(data.cleanup){setCleanupJob(data.cleanup);if(['queued','running'].includes(data.cleanup.status))setCleanupTaskId(data.cleanup.id)}
    }catch{setHealth({ok:false})}
    finally{setSettingsLoaded(true)}
  },[onThemeChange]);
  useEffect(()=>{loadDashboard()},[loadDashboard]);
  useEffect(()=>{let active=true;const heartbeat=()=>axios.post(`${API}/clients/heartbeat`,{deviceId:clientId,name:dashboardDeviceName(clientId)}).then(({data})=>{if(active)setClients(data)}).catch(()=>{});heartbeat();const timer=setInterval(heartbeat,20000);const onVisibility=()=>{if(document.visibilityState==='visible')heartbeat()};document.addEventListener('visibilitychange',onVisibility);return()=>{active=false;clearInterval(timer);document.removeEventListener('visibilitychange',onVisibility)}},[clientId]);
  useEffect(()=>{if(settingsLoaded)axios.put(`${API}/settings`,settings).catch(()=>{})},[settings,settingsLoaded]);
  useEffect(()=>{if(!settingsLoaded)return;const key=`${settings.source}\n${settings.destination}\n${settings.target}`;if(trackedScanSettings.current===null){trackedScanSettings.current=key;return}if(trackedScanSettings.current!==key){trackedScanSettings.current=key;setScan(null);setScanId('')}},[settings.source,settings.destination,settings.target,settingsLoaded]);
  useEffect(()=>{if(!settingsLoaded)return;if(trackedSource.current===null){trackedSource.current=settings.source;return}if(trackedSource.current!==settings.source){trackedSource.current=settings.source;setSourceSize(0)}},[settings.source,settingsLoaded]);
  useEffect(()=>{let active=true;const refresh=()=>axios.get(`${API}/system`).then(({data})=>{if(!active)return;setMetrics(data);setCpuTrail(old=>[...old.slice(-23),{t:new Date().toLocaleTimeString([],{minute:'2-digit',second:'2-digit'}),cpu:data.cpu}])}).catch(()=>{});refresh();const timer=setInterval(refresh,1500);return()=>{active=false;clearInterval(timer)}},[]);
  useEffect(()=>{if(!settings.destination)return;let active=true;const refresh=()=>axios.get(`${API}/destination-space`,{params:{path:settings.destination}}).then(({data})=>{if(active)setDestinationFree(data.freeSpace)}).catch(()=>{if(active)setDestinationFree(0)});refresh();const timer=setInterval(refresh,2500);return()=>{active=false;clearInterval(timer)}},[settings.destination]);
  useEffect(()=>{if(!settingsLoaded)return;const key=`${settings.destination}\n${settings.source}`;if(checkedDestination.current===null){checkedDestination.current=key;return}if(!settings.destination||checkedDestination.current===key)return;const timer=setTimeout(()=>{checkedDestination.current=key;axios.post(`${API}/destination/inspect`,{path:settings.destination,source:settings.source}).then(({data})=>{if(data.hasContent)setDestinationReview(data)}).catch(()=>{})},450);return()=>clearTimeout(timer)},[settings.destination,settings.source,settingsLoaded]);

  useEffect(()=>{
    if(!scanTaskId)return;let active=true;
    const poll=()=>axios.get(`${API}/scans/${scanTaskId}`).then(({data})=>{
      if(!active)return;
      setScanProgress(data.progress);
      if(data.status==='completed'){
        setBusy(false);setScanTaskId('');
        if(data.source===settings.source&&data.destination===settings.destination&&data.target===settings.target){setScan(data.summary);setScanId(data.id);setSourceSize(data.summary.stats.sourceBytes);setToast(`${data.summary.stats.readableVideos.toLocaleString()} readable videos found`)}
        else setToast('Folder or channel settings changed during the scan. Scan again to update the plan.')
      }
      if(data.status==='failed'||data.status==='cancelled'){setBusy(false);setScanTaskId('');if(data.status==='cancelled')setToast('Scan stopped.');else setToast(data.error||'The scan could not be completed.')}
    }).catch((error)=>{if(active){setBusy(false);setScanTaskId('');setToast(error.response?.data?.detail||'The scan connection was lost.')}});
    poll();const timer=setInterval(poll,700);return()=>{active=false;clearInterval(timer)}
  },[scanTaskId,settings.source,settings.destination,settings.target]);

  useEffect(()=>{
    if(!job||['completed','partial','failed','cancelled','interrupted'].includes(job.status))return;let active=true;
    const poll=()=>axios.get(`${API}/jobs/${job.id}`).then(({data})=>{
      if(!active)return;setJob(data);
      if(['completed','partial','failed','cancelled'].includes(data.status)){
        loadHistory();setToast(data.status==='completed'?'Your trip videos are ready':`Run ${data.status}`);
        if(settings.openAfter&&data.result?.runFolder&&data.status!=='failed')axios.post(`${API}/open-folder`,{path:data.result.runFolder}).catch(()=>{});
      }
    }).catch(()=>{});
    poll();const timer=setInterval(poll,800);return()=>{active=false;clearInterval(timer)}
  },[job?.id,job?.status,loadHistory,settings.openAfter]);

  const chooseFolder=async(key:'source'|'destination')=>{setPickerBusy(key);try{const {data}=await axios.get(`${API}/pick-folder`,{timeout:125000});if(data.path)patchSettings({[key]:data.path})}catch(error:any){setToast(error.response?.data?.detail||(error.code==='ECONNABORTED'?'The folder picker took too long. Try again or paste the folder path.':'Use the path field to enter a folder location.'))}finally{setPickerBusy('')}};
  const beginCleanup=async(mode:'archive'|'clear')=>{try{const {data}=await axios.post(`${API}/destination/cleanup`,{path:settings.destination,source:settings.source,mode});setCleanupTaskId(data.id);setCleanupJob(data);setDestinationReview(null)}catch(error:any){setToast(error.response?.data?.detail||'Could not prepare the destination.')}};
  const startScan=async()=>{
    setBusy(true);setScan(null);setScanId('');setScanProgress(null);
    try{const {data}=await axios.post(`${API}/scans`,{source:settings.source,destination:settings.destination,target:settings.target});setScanTaskId(data.id);setScanProgress(data.progress)}
    catch(error:any){setBusy(false);setToast(error.response?.data?.detail||'Could not start scanning. Check both folder paths.')}
  };
  const cancelScan=async()=>{if(!scanTaskId)return;try{await axios.post(`${API}/scans/${scanTaskId}/cancel`);setToast('Stopping scan…')}catch(error:any){setToast(error.response?.data?.detail||'Could not stop the scan.')}};
  const beginRun=async()=>{
    setPreview(false);
    try{const {data}=await axios.post(`${API}/jobs`,{scanId,source:settings.source,destination:settings.destination,target:settings.target,workflow:settings.workflow,quality:settings.quality});setJob(data);setToast('Run started in the background.')}
    catch(error:any){setToast(error.response?.data?.detail||'Could not start the run. Scan the folders again.')}
  };
  const resumeRun=async()=>{if(!job)return;try{const {data}=await axios.post(`${API}/jobs/${job.id}/resume`);setJob(data);setToast('Resuming from completed files and sets.')}catch(error:any){setToast(error.response?.data?.detail||'Could not resume this run.')}};
  const cancel=async()=>{if(job)try{await axios.post(`${API}/jobs/${job.id}/cancel`);setJob(old=>old?{...old,status:'cancelling'}:old)}catch(error:any){setToast(error.response?.data?.detail||'Could not request cancellation.')}};
  const openOutput=async(path?:string)=>{if(!path)return;try{await axios.post(`${API}/open-folder`,{path})}catch(error:any){setToast(error.response?.data?.detail||'Unable to open the output folder.')}};
  useEffect(()=>{if(!cleanupTaskId)return;let active=true;const poll=()=>axios.get(`${API}/destination/cleanup/${cleanupTaskId}`).then(({data})=>{if(!active)return;setCleanupJob(data);if(['completed','partial','failed'].includes(data.status)){setCleanupTaskId('');if(data.status==='completed')setToast(data.result?.mode==='archive'?`Archived destination contents to ${data.result.archivePath}. Start a scan when ready.`:'Moved destination contents to Trash. Start a scan when ready.');else setToast(data.error||`Destination cleanup ${data.status}; review issues before scanning.`)}}).catch((error)=>{if(active){setCleanupTaskId('');setToast(error.response?.data?.detail||'Destination cleanup connection was lost.')}});poll();const timer=setInterval(poll,650);return()=>{active=false;clearInterval(timer)}},[cleanupTaskId]);

  const activeJob=!!job&&!['completed','partial','failed','cancelled','interrupted'].includes(job.status);
  const currentFree=destinationFree||scan?.freeSpace||0;
  const otherClients=clients.filter(client=>client.deviceId!==clientId);
  const targetCount=settings.target==='both'?2:1;
  const estimatedBytes=useMemo(()=>{
    if(!scan)return 0;
    let result=settings.workflow==='compile'?0:scan.stats.videoBytes*targetCount;
    if(settings.workflow!=='curate'){
      const bitRate=settings.quality==='4k'?40_000_000:settings.quality==='1080p'?8_000_000:8_000_000;
      result+=scan.stats.totalDuration*targetCount*(bitRate+384_000)/8;
    }
    return result;
  },[scan,settings.workflow,settings.quality,targetCount]);
  const lowSpace=!!scan&&currentFree<estimatedBytes*1.15;
  const plans=scan?.planSummary||[];
  const workflows=[
    {key:'curate',icon:<ContentCopyRoundedIcon/>,title:'Curate files',desc:'Copy, rename, and sort clips into duration-limited sets.'},
    {key:'compile',icon:<MovieCreationRoundedIcon/>,title:'Compile videos',desc:'Create one compiled video per set.'},
    {key:'both_workflows',icon:<AutoAwesomeRoundedIcon/>,title:'Curate + compile',desc:'Save clips and a compiled video in each set.'},
  ];

  return <div className="app-shell">
    <header className="topbar">
      <div className="brand"><div className="brand-mark"><VideoLibraryRoundedIcon fontSize="small"/></div><span>trips<span style={{color:'var(--accent)'}}>.</span>video</span><span className="workspace-label">LOCAL WORKSPACE</span></div>
      <Stack direction="row" spacing={1} alignItems="center"><Chip size="small" icon={<span className="status-dot"/>} label="HOST ONLINE" sx={{bgcolor:'var(--success-surface)',color:'var(--success-text)',fontWeight:650,fontSize:11}}/><Tooltip title="Run history"><IconButton onClick={()=>setSide('history')}><HistoryRoundedIcon fontSize="small"/></IconButton></Tooltip><Tooltip title="Settings"><IconButton onClick={()=>setSide('settings')}><SettingsRoundedIcon fontSize="small"/></IconButton></Tooltip></Stack>
    </header>
    <div className="intro"><div className="eyebrow">YOUR FOOTAGE, FINALLY IN ORDER</div><Typography variant="h4" sx={{fontSize:{xs:30,sm:38}}}>Make room for the good stuff.</Typography><Typography color="text.secondary" sx={{mt:1,fontSize:14}}>Sort, curate, and compile your trip footage. Everything stays on the host computer.</Typography></div>
    {health&&!health.ok&&<Alert severity="error" sx={{mb:2}}>The local service is not connected. Start it with <code>./start.sh</code> to use the workspace.</Alert>}
    <Paper className="panel network-panel" sx={{p:{xs:1.8,sm:2.2},mb:2.2}}>
      <Stack direction={{xs:'column',sm:'row'}} justifyContent="space-between" alignItems={{sm:'center'}} gap={1}>
        <div><Typography className="section-label">Wi-Fi access</Typography><Typography variant="caption" color="text.secondary">Open one of these URLs on another device connected to the same network.</Typography></div>
        <Stack direction="row" alignItems="center" spacing={.8}><Chip size="small" label={`${otherClients.length} other device${otherClients.length===1?'':'s'} connected`} sx={{fontWeight:650}}/><Button size="small" onClick={managePin}>{pinEnabled?'Disable PIN':'Enable PIN'}</Button></Stack>
      </Stack>
      {networkUrls.length?<Stack direction="row" flexWrap="wrap" gap={.8} sx={{mt:1.2}}>{networkUrls.map(item=><Box key={`${item.interface}-${item.ip}`} component="a" href={item.url} target="_blank" rel="noreferrer" className="network-address" title={`${item.interface} · ${item.url}`}>{item.url}</Box>)}</Stack>:<Typography variant="caption" color="text.secondary" display="block" sx={{mt:1}}>No LAN address detected. Check the terminal for Vite’s Network URL.</Typography>}
      <Divider sx={{my:1.2}}/>
      <Typography variant="caption" color="text.secondary" display="block" sx={{mb:.7}}>Other devices currently viewing this dashboard:</Typography>
      {otherClients.length?<Stack direction="row" flexWrap="wrap" gap={.7}>{otherClients.map(client=><Stack key={client.deviceId} direction="row" alignItems="center" spacing={.3}><Chip size="small" variant="outlined" label={`${client.name} · ${client.ip}`}/><Button size="small" onClick={()=>renameClient(client)}>Rename</Button><Button size="small" color="error" onClick={()=>disconnectClient(client)}>Disconnect</Button></Stack>)}</Stack>:<Typography variant="caption" color="text.secondary">None yet. This list updates while the dashboard is open.</Typography>}
      {blockedClients.length>0&&<Stack direction="row" flexWrap="wrap" gap={.6} sx={{mt:1}}>{blockedClients.map(client=><Chip key={client.deviceId} size="small" color="warning" label={`${client.name} disconnected`} onDelete={()=>reconnectClient(client)}/>)}</Stack>}
    </Paper>

    <div className="main-grid"><div className="responsive-stack">
      <Paper className="panel" sx={{p:{xs:2,sm:2.5}}}><Stack direction={{xs:'column',sm:'row'}} spacing={1.2} alignItems={{sm:'center'}}><FormControl size="small" fullWidth><Typography variant="caption" color="text.secondary" sx={{mb:.5}}>Saved trip profiles</Typography><Select displayEmpty value={selectedProfileId} onChange={e=>{const id=e.target.value;setSelectedProfileId(id);const profile=profiles.find(item=>item.id===id);if(profile){const profileSettings:Settings={...defaults,...profile.settings,theme:profile.settings.theme==='dark'?'dark':'light'};setSettings(profileSettings);onThemeChange(profileSettings.theme);setScan(null);setScanId('');setToast(`Loaded profile “${profile.name}”.`)}}}><MenuItem value=""><em>Select a saved profile</em></MenuItem>{profiles.map(profile=><MenuItem key={profile.id} value={profile.id}>{profile.name}</MenuItem>)}</Select></FormControl><Stack direction="row" spacing={1}><Button variant="outlined" onClick={()=>{const name=window.prompt('Name this trip profile');if(name?.trim())saveProfile(name.trim())}}>Save current</Button><Button color="error" disabled={!selectedProfileId} onClick={deleteProfile}>Delete</Button></Stack></Stack></Paper>
      <Paper className="panel" sx={{p:{xs:2,sm:2.5}}}>
        <Stack direction="row" alignItems="center" spacing={1} sx={{mb:2.2}}><span className="step-num">01</span><Typography className="section-label">Your folders</Typography></Stack>
        <Stack spacing={1.8}>
          <div><Typography variant="body2" fontWeight={650} sx={{mb:.7}}>Source folder <Typography component="span" variant="caption" color="text.secondary">· Original footage stays untouched</Typography></Typography><div className="path-row"><TextField fullWidth size="small" value={settings.source} onChange={e=>patchSettings({source:e.target.value})} placeholder="Choose or paste a folder path" inputProps={{className:'mono',style:{fontSize:12}}} InputProps={{startAdornment:<InputAdornment position="start"><VideoLibraryRoundedIcon sx={{fontSize:18,color:'var(--text-muted)'}}/></InputAdornment>}}/><Button variant="outlined" disabled={!!pickerBusy||remoteAccess} onClick={()=>chooseFolder('source')} startIcon={<FolderOpenRoundedIcon/>} sx={{whiteSpace:'nowrap'}}>{pickerBusy==='source'?'Opening…':'Browse'}</Button></div></div>
          <div><Typography variant="body2" fontWeight={650} sx={{mb:.7}}>Destination folder <Typography component="span" variant="caption" color="text.secondary">· Where organized outputs will live</Typography></Typography><div className="path-row"><TextField fullWidth size="small" value={settings.destination} onChange={e=>patchSettings({destination:e.target.value})} placeholder="Choose or paste a folder path" inputProps={{className:'mono',style:{fontSize:12}}} InputProps={{startAdornment:<InputAdornment position="start"><StorageRoundedIcon sx={{fontSize:18,color:'var(--text-muted)'}}/></InputAdornment>}}/><Button variant="outlined" disabled={!!pickerBusy||remoteAccess} onClick={()=>chooseFolder('destination')} startIcon={<FolderOpenRoundedIcon/>} sx={{whiteSpace:'nowrap'}}>{pickerBusy==='destination'?'Opening…':'Browse'}</Button></div></div>
          {remoteAccess&&<Typography variant="caption" color="text.secondary">Connected over Wi‑Fi. Enter folder paths from the host computer; Browse is available on the host.</Typography>}
        </Stack>
      </Paper>

      <Paper className="panel" sx={{p:{xs:2,sm:2.5}}}>
        <Stack direction="row" alignItems="center" spacing={1} sx={{mb:2}}><span className="step-num">02</span><Typography className="section-label">Choose your workflow</Typography></Stack>
        <Stack direction={{xs:'column',md:'row'}} spacing={1.1}>{workflows.map(item=><div key={item.key} role="button" tabIndex={0} onClick={()=>patchSettings({workflow:item.key as Settings['workflow']})} onKeyDown={e=>e.key==='Enter'&&patchSettings({workflow:item.key as Settings['workflow']})} className={`workflow-card ${settings.workflow===item.key?'active':''}`} style={{flex:1}}><div style={{color:settings.workflow===item.key?'var(--accent)':'var(--text-secondary)',marginBottom:7}}>{item.icon}</div><Typography variant="body2" fontWeight={700}>{item.title}</Typography><Typography variant="caption" color="text.secondary" display="block" sx={{lineHeight:1.5,mt:.5}}>{item.desc}</Typography></div>)}</Stack>
        <Divider sx={{my:2}}/><Stack direction={{xs:'column',sm:'row'}} spacing={2} alignItems={{sm:'center'}}>
          <div style={{flex:1}}><Typography variant="body2" fontWeight={650} sx={{mb:.8}}>Channel target</Typography><FormControl size="small" fullWidth><Select value={settings.target} onChange={e=>patchSettings({target:e.target.value as Settings['target']})}><MenuItem value="main">YouTube Main · up to 20 min</MenuItem><MenuItem value="backup">YouTube Backup · up to 9 hours</MenuItem><MenuItem value="both">Main + Backup · both plans</MenuItem></Select></FormControl></div>
          {settings.workflow!=='curate'&&<div style={{flex:1}}><Typography variant="body2" fontWeight={650} sx={{mb:.8}}>Export quality</Typography><FormControl size="small" fullWidth><Select value={settings.quality} onChange={e=>patchSettings({quality:e.target.value as Settings['quality']})}><MenuItem value="4k">4K · 2160p</MenuItem><MenuItem value="1080p">1080p · recommended</MenuItem><MenuItem value="original">Original · fit to set</MenuItem></Select></FormControl></div>}
        </Stack>
      </Paper>

      <Paper className="panel" sx={{p:0,overflow:'hidden'}}>
        <Stack direction={{xs:'column',sm:'row'}} justifyContent="space-between" alignItems={{sm:'center'}} sx={{p:2.3,pb:1.8,gap:1}}>
          <Stack direction="row" alignItems="center" spacing={1}><span className="step-num">03</span><Typography className="section-label">Scan & trip statistics</Typography>{scan&&<Chip size="small" label="Scan complete" color="success" sx={{height:22,fontWeight:650}}/>}</Stack>
          {busy?<Button size="small" color="error" variant="outlined" startIcon={<CloseRoundedIcon/>} onClick={cancelScan}>Stop scan</Button>:<Button size="small" variant="outlined" startIcon={<RefreshRoundedIcon/>} onClick={startScan} disabled={!settings.source||!settings.destination}>Scan folders</Button>}
        </Stack>

        {busy&&scanProgress&&<Box sx={{px:2.5,pb:2.5}}>
          <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{mb:1}}><Typography variant="body2" fontWeight={700}>{scanProgress.stageLabel||'Preparing scan'}</Typography><Typography variant="caption" color="text.secondary">{scanProgress.stageLabel?.startsWith('Cancelling')?`Stopping after this file · about ${elapsed((scanProgress as any).currentFileEtaSeconds||5)}`:`Elapsed ${elapsed(scanProgress.elapsedSeconds)} · Remaining ${scanProgress.etaSeconds==null?'estimating…':elapsed(scanProgress.etaSeconds)}`}</Typography></Stack>
          <LinearProgress variant={scanProgress.percent===null?'indeterminate':'determinate'} value={scanProgress.percent||0} sx={{height:8,borderRadius:8,mb:1.2}}/>
          <Stack direction="row" spacing={2} flexWrap="wrap" useFlexGap sx={{mb:1.2}}><Typography variant="caption" color="text.secondary">{scanProgress.filesDiscovered.toLocaleString()} files indexed</Typography><Typography variant="caption" color="text.secondary">{bytes(scanProgress.scannedBytes)} folder size counted</Typography><Typography variant="caption" color="text.secondary">{scanProgress.videoCandidates.toLocaleString()} video candidates</Typography>{scanProgress.stage==='probe'&&<Typography variant="caption" color="text.secondary">{scanProgress.filesProbed.toLocaleString()} / {scanProgress.videoCandidates.toLocaleString()} checked · {scanProgress.readableVideos.toLocaleString()} readable · {scanProgress.unreadableVideos.toLocaleString()} issues</Typography>}</Stack>
          <Typography variant="caption" color="text.secondary" className="mono" sx={{display:'block',overflow:'hidden',whiteSpace:'nowrap',textOverflow:'ellipsis'}} title={scanProgress.currentPath}>{scanProgress.currentPath||'Preparing folder index…'}</Typography>
        </Box>}

        {!busy&&!scan&&<Box className="dropzone" sx={{m:2,p:3,textAlign:'center'}}><VideoLibraryRoundedIcon sx={{color:'var(--accent)',fontSize:29,mb:1}}/><Typography variant="body2" fontWeight={650}>Scan for a trip overview</Typography><Typography variant="caption" color="text.secondary" display="block" sx={{mt:.4}}>You’ll get storage, runtime, format and set estimates. The full clip list stays out of the dashboard.</Typography></Box>}

        {scan&&<Box sx={{px:2.2,pb:2.2}}>
          <div className="metric-grid">
            <div className="metric-card"><Typography variant="caption" color="text.secondary">Readable videos</Typography><div className="metric-value">{scan.stats.readableVideos.toLocaleString()}</div><Typography className="metric-caption">of {scan.stats.fileCount.toLocaleString()} files in source</Typography></div>
            <div className="metric-card"><Typography variant="caption" color="text.secondary">Total runtime</Typography><div className="metric-value" style={{fontSize:19}}>{duration(scan.stats.totalDuration)}</div><Typography className="metric-caption">avg {duration(scan.stats.averageDuration)} · longest {duration(scan.stats.longestDuration)}</Typography></div>
            <div className="metric-card"><Typography variant="caption" color="text.secondary">Video footprint</Typography><div className="metric-value">{bytes(scan.stats.videoBytes)}</div><Typography className="metric-caption">source folder {bytes(scan.stats.sourceBytes)}</Typography></div>
            <div className="metric-card"><Typography variant="caption" color="text.secondary">Estimated output</Typography><div className="metric-value">{bytes(estimatedBytes)}</div><Typography className="metric-caption">{bytes(currentFree)} available · estimate varies</Typography></div>
          </div>
          <Stack direction={{xs:'column',sm:'row'}} spacing={1} sx={{mt:1.3}}>
            <Paper variant="outlined" sx={{p:1.4,flex:1,borderRadius:2.5}}><Typography variant="caption" color="text.secondary">Video checks</Typography><Typography variant="body2" fontWeight={700} sx={{mt:.4}}>{scan.stats.videoCandidates.toLocaleString()} candidates · {scan.stats.readableVideos.toLocaleString()} readable</Typography><Typography variant="caption" color="text.secondary">{scan.stats.unreadableVideos.toLocaleString()} unreadable · {scan.stats.averageFps.toFixed(1)} avg FPS</Typography></Paper>
            <Paper variant="outlined" sx={{p:1.4,flex:1,borderRadius:2.5}}><Typography variant="caption" color="text.secondary">Set plan summary</Typography>{plans.map(p=><Typography key={p.channel} variant="body2" fontWeight={700} sx={{mt:.4}}>{p.channelFolder}: {p.setCount.toLocaleString()} sets · {duration(p.plannedDuration)} planned</Typography>)}<Typography variant="caption" color="text.secondary">Planning remains oldest first; sets are grouped internally.</Typography></Paper>
          </Stack>
          <Stack direction="row" spacing={.8} flexWrap="wrap" useFlexGap sx={{mt:1.3}}>{Object.entries(scan.stats.codecCounts).slice(0,6).map(([codec,count])=><Chip key={codec} size="small" variant="outlined" label={`${codec} · ${count}`} sx={{textTransform:'uppercase'}}/>)}{Object.entries(scan.stats.resolutionCounts).slice(0,4).map(([resolution,count])=><Chip key={resolution} size="small" variant="outlined" label={`${resolution} · ${count}`}/>)}</Stack>
          {lowSpace&&<Alert severity="warning" sx={{mt:1.5}}>Destination space may be low. Estimated output is {bytes(estimatedBytes)}; currently available is {bytes(currentFree)}.</Alert>}
          {scan.exceptionCount>0&&<Alert severity="warning" icon={<WarningAmberRoundedIcon/>} sx={{mt:1.5}} action={<Button color="inherit" size="small" onClick={()=>setExceptionsOpen(true)}>Review</Button>}>{scan.exceptionCount.toLocaleString()} exception{scan.exceptionCount===1?'':'s'} need attention: unreadable files or clips longer than a selected channel limit.</Alert>}
          <Divider sx={{my:1.7}}/><Stack direction="row" justifyContent="space-between" alignItems="center" flexWrap="wrap" gap={1}><Typography variant="caption" color="text.secondary">No clip list or set preview is loaded. Exceptions are shown only when present.</Typography><Button variant="contained" endIcon={<PlayArrowRoundedIcon/>} disabled={!scan.stats.readableVideos||activeJob} onClick={()=>setPreview(true)}>{activeJob?'Run in progress':'Review stats & start'}</Button></Stack>
        </Box>}
      </Paper>

      {job&&<Paper className="panel" sx={{p:2.3}}>
        <Stack direction="row" alignItems="center" justifyContent="space-between"><Stack direction="row" spacing={1} alignItems="center"><span className="step-num"><PlayArrowRoundedIcon sx={{fontSize:14}}/></span><div><Typography className="section-label">Processing progress</Typography><Typography variant="caption" color="text.secondary">{job.progress.currentSet||job.operation}</Typography></div></Stack><Stack direction="row" spacing={1} alignItems="center"><Chip size="small" label={job.status.toUpperCase()} color={job.status==='completed'?'success':job.status==='failed'?'error':'default'}/>{activeJob&&job.status!=='cancelling'&&<Button size="small" color="error" onClick={cancel}>Cancel</Button>}</Stack></Stack>
        <Stack direction="row" flexWrap="wrap" gap={.6} sx={{my:1}}>{['verify',...(job.progress.filesToCopy>0?['copy']:[]),...(job.progress.encodeClipsTotal>0?['encode']:[]),'complete'].map((stage,index)=>{const stages=['verify',...(job.progress.filesToCopy>0?['copy']:[]),...(job.progress.encodeClipsTotal>0?['encode']:[]),'complete'];const current=stages.indexOf(job.progress.stage);const done=['completed','partial','cancelled'].includes(job.status)||index<current;const active=index===current;return <Chip key={stage} size="small" variant={active?'filled':'outlined'} color={done?'success':active?'primary':'default'} label={`${done?'✓ ':''}${stage==='verify'?'Verify':stage==='copy'?'Copy':stage==='encode'?'Encode':'Finish'}`}/>})}</Stack>
        {job.status==='interrupted'&&<Alert severity="warning" sx={{mt:1.2}} action={<Button color="inherit" size="small" onClick={resumeRun}>Resume</Button>}>The app stopped during this run. Resume will verify the source and continue from completed files and sets.</Alert>}
        {job.status==='cancelling'&&<Alert severity="info" sx={{mt:1.2}}>{job.progress.currentFile?`Cancelling after ${job.progress.currentFile} finishes · estimated ${elapsed(job.progress.currentFileRemainingSeconds??job.progress.currentFileEtaSeconds??5)} remaining.`:'Cancelling at the next safe point; waiting for the current operation to finish.'}</Alert>}
        <Stack direction="row" spacing={2} flexWrap="wrap" useFlexGap sx={{mt:1.5,mb:1}}><Typography variant="caption" color="text.secondary">Elapsed {elapsed(job.progress.elapsedSeconds)}</Typography><Typography variant="caption" color="text.secondary">Remaining {job.progress.etaSeconds==null?'calculating…':elapsed(job.progress.etaSeconds)}</Typography><Typography variant="caption" color="text.secondary">{job.progress.setsCompleted}/{job.progress.setsTotal} sets · {job.progress.failed} failed</Typography></Stack>
        {job.progress.stage==='verify'&&<Typography variant="caption" color="text.secondary" className="mono" sx={{display:'block',mb:1.3,overflow:'hidden',whiteSpace:'nowrap',textOverflow:'ellipsis'}} title={job.progress.currentPath}>Verifying {job.progress.filesDiscovered||0} source files · {job.progress.currentPath||'Indexing source folders…'}</Typography>}
        <Stack spacing={1.6}>
          <ProgressRow title="Sets completed" detail={`${job.progress.setsCompleted} of ${job.progress.setsTotal}`} percent={job.progress.setsTotal?job.progress.setsCompleted*100/job.progress.setsTotal:0}/>
          {job.progress.filesToCopy>0&&<ProgressRow title="Copying originals" detail={`${bytes(job.progress.copyBytes)} / ${bytes(job.progress.copyBytesTotal)} · ${job.progress.filesCopied}/${job.progress.filesToCopy} files`} percent={job.progress.copyPercent} foot={`${bytes(job.progress.copySpeedBytesPerSecond||0)}/s${job.progress.currentFile?` · ${job.progress.currentFile}`:''}`}/>}
          {job.progress.encodeClipsTotal>0&&<ProgressRow title="Encoding compiled videos" detail={`${job.progress.encodeClipsCompleted}/${job.progress.encodeClipsTotal} clips · ${duration(job.progress.encodeVideoSecondsDone)} / ${duration(job.progress.encodeVideoSecondsTotal)}`} percent={job.progress.encodePercent} foot={`${bytes(job.progress.encodedBytes)} encoded${job.progress.currentFile?` · ${job.progress.currentFile} (${pct(job.progress.encodeCurrentPercent)} of this clip)`:''}`}/>}
        </Stack>
        {job.error&&<Alert severity="error" sx={{mt:1.5}}>{job.error}</Alert>}{job.result?.errors?.map((error,index)=><Alert key={index} severity="warning" sx={{mt:1}}>{error.file||error.set}: {error.error}</Alert>)}{job.result?.errorsTruncated&&<Typography variant="caption" color="text.secondary" sx={{mt:1,display:'block'}}>Showing first 100 of {job.result.errorCount} processing errors.</Typography>}
        <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{mt:1.5}}><Typography variant="caption" color="text.secondary">{job.operation}{job.progress.currentFile?` · ${job.progress.currentFile}`:''}{job.result?.outputCount!==undefined?` · ${job.result.outputCount.toLocaleString()} outputs created`:''}</Typography>{job.result?.runFolder&&<Button size="small" onClick={()=>openOutput(job.result?.runFolder)}>Open output folder</Button>}</Stack>
      </Paper>}
    </div>

    {cleanupJob&&['queued','running'].includes(cleanupJob.status)&&<Paper className="panel" sx={{mb:2,p:2.2}}><Typography variant="body2" fontWeight={700}>{cleanupJob.progress.stageLabel||'Preparing destination'}</Typography><LinearProgress variant={cleanupJob.progress.percent==null?'indeterminate':'determinate'} value={cleanupJob.progress.percent||0} sx={{height:8,borderRadius:8,my:1}}/><Stack direction="row" spacing={2} flexWrap="wrap" useFlexGap><Typography variant="caption" color="text.secondary">{cleanupJob.progress.itemsDone}/{cleanupJob.progress.itemsTotal} items {cleanupJob.progress.stage==='index'?'queued to move':'moved'}</Typography><Typography variant="caption" color="text.secondary">{cleanupJob.progress.filesIndexed.toLocaleString()} files indexed</Typography><Typography variant="caption" color="text.secondary">{bytes(cleanupJob.progress.stage==='index'?cleanupJob.progress.bytesIndexed:cleanupJob.progress.bytesMoved)} {cleanupJob.progress.stage==='index'?'measured':'moved'} · {elapsed(cleanupJob.progress.elapsedSeconds)} elapsed</Typography></Stack><Typography variant="caption" className="mono" color="text.secondary" sx={{display:'block',mt:.7,overflow:'hidden',whiteSpace:'nowrap',textOverflow:'ellipsis'}} title={cleanupJob.progress.currentPath}>{cleanupJob.progress.currentPath||'Preparing…'}</Typography></Paper>}
    {cleanupJob&&['partial','failed'].includes(cleanupJob.status)&&<Paper className="panel" sx={{mb:2,p:2.2}}><Alert severity="warning">Destination cleanup {cleanupJob.status}: {cleanupJob.error||`${cleanupJob.result?.errorCount||0} item(s) could not be moved. Review the issues before scanning.`}</Alert>{cleanupJob.result?.errors.map((item,index)=><Typography key={`${item.path}-${index}`} variant="caption" color="text.secondary" display="block" sx={{mt:.7,overflowWrap:'anywhere'}}>{item.path}: {item.message}</Typography>)}</Paper>}

    <aside className="responsive-stack">
      <Paper className="panel" sx={{p:2.3}}><Stack direction="row" alignItems="center" justifyContent="space-between"><Typography className="section-label">Your system</Typography><Chip size="small" label="LIVE" sx={{height:20,fontSize:9,bgcolor:'var(--success-surface)',color:'var(--success-text)',fontWeight:700}}/></Stack>
        <Stack spacing={1.1} sx={{mt:1.7}}>
          <div className="metric-card"><Stack direction="row" justifyContent="space-between" alignItems="center"><Stack direction="row" spacing={.8} alignItems="center"><MemoryRoundedIcon sx={{fontSize:16,color:'var(--accent)'}}/><Typography variant="caption" color="text.secondary">CPU usage</Typography></Stack><Typography variant="caption" fontWeight={700}>{Math.round(metrics.cpu||0)}%</Typography></Stack><div className="chart-wrap"><ResponsiveContainer width="100%" height="100%"><AreaChart data={cpuTrail}><defs><linearGradient id="cpuFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="var(--accent)" stopOpacity={.22}/><stop offset="100%" stopColor="var(--accent)" stopOpacity={0}/></linearGradient></defs><CartesianGrid vertical={false} stroke="var(--chart-grid)"/><XAxis dataKey="t" hide/><ChartTooltip contentStyle={{fontSize:11,borderRadius:9,border:'1px solid var(--border)',backgroundColor:'var(--surface-raised)',color:'var(--text-primary)'}} itemStyle={{color:'var(--text-primary)'}} labelStyle={{color:'var(--text-secondary)'}}/><Area type="monotone" dataKey="cpu" stroke="var(--accent)" fill="url(#cpuFill)" strokeWidth={2} isAnimationActive={false}/></AreaChart></ResponsiveContainer></div></div>
          <div className="metric-card"><Stack direction="row" justifyContent="space-between"><Typography variant="caption" color="text.secondary">Memory</Typography><Typography variant="caption" fontWeight={700}>{Math.round(metrics.memoryPercent||0)}%</Typography></Stack><Typography variant="body2" fontWeight={700} sx={{mt:.6}}>{bytes(metrics.memoryUsed)} <Typography component="span" variant="caption" color="text.secondary">of {bytes(metrics.memoryTotal)}</Typography></Typography><div className="disk-meter"><span style={{width:`${metrics.memoryPercent||0}%`,background:'var(--coral)'}}/></div></div>
          <div className="metric-card"><Typography variant="caption" color="text.secondary">Source folder size</Typography><Typography className="metric-value" sx={{fontSize:19,mt:.5}}>{busy&&scanProgress?bytes(scanProgress.scannedBytes):(sourceSize||scan?.stats.sourceBytes)?bytes(sourceSize||scan?.stats.sourceBytes||0):'—'}</Typography><Typography variant="caption" color="text.secondary" sx={{display:'block',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap',mt:.2}} title={settings.source}>{settings.source||'Choose a source folder'}</Typography></div>
          <div className="metric-card"><Stack direction="row" spacing={.8} alignItems="center"><StorageRoundedIcon sx={{fontSize:15,color:'var(--accent)'}}/><Typography variant="caption" color="text.secondary">Destination free</Typography></Stack><Typography className="metric-value" sx={{fontSize:19,mt:.5}}>{currentFree?bytes(currentFree):'—'}</Typography><Typography variant="caption" color="text.secondary" sx={{display:'block',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap',mt:.2}} title={settings.destination}>{settings.destination||'Choose a destination folder'}</Typography></div>
        </Stack>
      </Paper>
      <Paper className="panel" sx={{p:2.3}}><Typography className="section-label">Useful details</Typography><Stack spacing={1.6} sx={{mt:1.5}}><Info icon={<AccessTimeRoundedIcon fontSize="small"/>} title="Oldest clips first" body="Capture timestamps drive chronological set planning."/><Info icon={<CheckCircleRoundedIcon fontSize="small"/>} title="Safe output folders" body="Each run gets a new folder. Originals are never changed."/><Info icon={<ErrorOutlineRoundedIcon fontSize="small"/>} title="Nothing is published" body="Files stay local. The app never uploads to YouTube."/></Stack></Paper>
      {history.length>0&&<Paper className="panel" sx={{p:2.3}}><Stack direction="row" justifyContent="space-between" alignItems="center"><Typography className="section-label">Recent runs</Typography><Button size="small" onClick={()=>setSide('history')}>View all</Button></Stack>{history.slice(0,3).map(item=><div key={item.id} className="activity-item"><Stack direction="row" justifyContent="space-between"><span>{new Date(item.startedAt).toLocaleDateString()}</span><Chip size="small" label={item.status} sx={{height:19,fontSize:9}}/></Stack><div style={{marginTop:5,overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}>{item.result?.runFolder||item.settings?.workflow}</div></div>)}</Paper>}
    </aside></div>

    <Dialog open={!!destinationReview} onClose={()=>setDestinationReview(null)} maxWidth="sm" fullWidth><DialogTitle sx={{fontWeight:700}}>Destination folder already has files</DialogTitle><DialogContent><Typography variant="body2" color="text.secondary" sx={{mb:1.5}}>{destinationReview?.entryCount?.toLocaleString()} top-level items are already in this folder. Choose whether to archive or clear them. This will not start a scan.</Typography>{!destinationReview?.canCleanup&&<Alert severity="warning" sx={{mb:1.5}}>{destinationReview?.safetyMessage}</Alert>}<Stack spacing={1}><Button variant="contained" disabled={!destinationReview?.canCleanup} onClick={()=>beginCleanup('archive')}>Archive existing contents</Button><Typography variant="caption" color="text.secondary">Moves items into a new Archived_YYYY-MM-DD_HH-mm-ss folder here.</Typography><Button color="warning" variant="outlined" disabled={!destinationReview?.canCleanup} onClick={()=>beginCleanup('clear')}>Clear (move to Trash)</Button><Typography variant="caption" color="text.secondary">Moves each item to the system Trash so it can be restored.</Typography></Stack></DialogContent><DialogActions><Button onClick={()=>setDestinationReview(null)}>Keep existing folder</Button></DialogActions></Dialog>

    <Dialog open={preview} onClose={()=>setPreview(false)} maxWidth="sm" fullWidth><DialogTitle sx={{fontWeight:700}}>Review trip summary</DialogTitle><DialogContent><Typography variant="body2" color="text.secondary" sx={{mb:2}}>The output will be written to a new run folder. The full clip and set lists remain hidden unless the scan found an exception.</Typography><Stack spacing={1} sx={{p:1.5,bgcolor:'var(--surface-soft)',borderRadius:2}}><Typography variant="body2"><b>{scan?.stats.readableVideos.toLocaleString()} videos</b> · {duration(scan?.stats.totalDuration||0)} total runtime</Typography><Typography variant="body2"><b>Planned sets:</b> {plans.map(p=>`${p.channelFolder} ${p.setCount}`).join(' · ')}</Typography><Typography variant="body2"><b>Workflow:</b> {settings.workflow==='both_workflows'?'Curate + compile':settings.workflow==='compile'?'Compile videos':'Curate files'}</Typography><Typography variant="body2"><b>Estimated output:</b> about {bytes(estimatedBytes)} · free space {bytes(currentFree)}</Typography><Typography variant="caption" color="text.secondary" sx={{wordBreak:'break-all'}}>Output: {settings.destination}/Trips_Run_…</Typography></Stack>{lowSpace&&<Alert severity="warning" sx={{mt:2}}>Available space may be low for this run.</Alert>}{scan?.exceptionCount? <Button sx={{mt:1}} onClick={()=>setExceptionsOpen(true)}>Review {scan.exceptionCount} exceptions</Button>:null}</DialogContent><DialogActions sx={{px:3,pb:2}}><Button onClick={()=>setPreview(false)}>Back</Button><Button variant="contained" startIcon={<PlayArrowRoundedIcon/>} onClick={beginRun}>Start processing</Button></DialogActions></Dialog>

    <Dialog open={exceptionsOpen} onClose={()=>setExceptionsOpen(false)} maxWidth="md" fullWidth><DialogTitle sx={{fontWeight:700}}>Scan exceptions</DialogTitle><DialogContent><Typography variant="body2" color="text.secondary" sx={{mb:1.5}}>Only items that need attention appear here.</Typography><Stack spacing={1}>{scan?.exceptions.map((item,index)=><Paper key={`${item.type}-${item.path}-${index}`} variant="outlined" sx={{p:1.3,borderRadius:2}}><Stack direction="row" justifyContent="space-between" gap={1}><Typography variant="body2" fontWeight={700}>{item.name}</Typography><Chip size="small" color={item.type==='unreadable'?'error':'warning'} label={item.type==='unreadable'?'Unreadable':'Over channel limit'}/></Stack><Typography variant="caption" color="text.secondary" display="block" sx={{mt:.4}}>{item.message}{item.duration?` Duration: ${duration(item.duration)}.`:''}</Typography><Typography className="mono" variant="caption" color="text.secondary" display="block" sx={{mt:.4,overflowWrap:'anywhere'}}>{item.path}</Typography></Paper>)}</Stack>{scan?.exceptionsTruncated&&<Alert severity="info" sx={{mt:1.5}}>Showing the first 100 exceptions. {scan.exceptionCount-100} more were counted.</Alert>}</DialogContent><DialogActions><Button onClick={()=>setExceptionsOpen(false)}>Close</Button></DialogActions></Dialog>

    <Drawer anchor="right" open={side!==null} onClose={()=>setSide(null)} PaperProps={{sx:{width:{xs:'100%',sm:420},p:2.5}}}><Stack direction="row" justifyContent="space-between" alignItems="center" sx={{mb:2}}><Typography variant="h6">{side==='history'?'Run history':'Preferences'}</Typography><IconButton onClick={()=>setSide(null)}><CloseRoundedIcon/></IconButton></Stack>{side==='history'?history.length?<Stack spacing={1.2}>{history.map(item=><Paper key={item.id} variant="outlined" sx={{p:1.6,borderRadius:2.5}}><Stack direction="row" justifyContent="space-between" alignItems="center"><Typography variant="body2" fontWeight={700}>{new Date(item.startedAt).toLocaleString()}</Typography><Chip size="small" label={item.status}/></Stack><Typography variant="caption" color="text.secondary" display="block" sx={{mt:.6}}>{item.settings?.workflow} · {item.settings?.target}</Typography>{item.result?.runFolder&&<Button size="small" sx={{mt:.6}} onClick={()=>openOutput(item.result.runFolder)}>Open output folder</Button>}{item.result?.errors?.length>0&&<Alert severity="warning" sx={{mt:1}}>{item.result.errors.length} issue(s) recorded</Alert>}</Paper>)}</Stack>:<Typography variant="body2" color="text.secondary">Completed runs will appear here.</Typography>:<Stack spacing={2}><Typography variant="caption" color="text.secondary">Your choices are saved on this host.</Typography><FormControl size="small"><Typography variant="caption" color="text.secondary" sx={{mb:.6}}>Theme</Typography><Select value={settings.theme} onChange={e=>patchSettings({theme:e.target.value as ThemeMode})}><MenuItem value="light"><Stack direction="row" spacing={1} alignItems="center"><LightModeRoundedIcon fontSize="small"/>Light theme</Stack></MenuItem><MenuItem value="dark"><Stack direction="row" spacing={1} alignItems="center"><DarkModeRoundedIcon fontSize="small"/>Dark theme</Stack></MenuItem></Select></FormControl><TextField label="Default source folder" size="small" value={settings.source} onChange={e=>patchSettings({source:e.target.value})}/><TextField label="Default destination folder" size="small" value={settings.destination} onChange={e=>patchSettings({destination:e.target.value})}/><FormControl size="small"><Typography variant="caption" sx={{mb:.5}}>Default workflow</Typography><Select value={settings.workflow} onChange={e=>patchSettings({workflow:e.target.value as Settings['workflow']})}><MenuItem value="curate">Curate files</MenuItem><MenuItem value="compile">Compile videos</MenuItem><MenuItem value="both_workflows">Curate + compile</MenuItem></Select></FormControl><FormControl size="small"><Typography variant="caption" sx={{mb:.5}}>Default channel target</Typography><Select value={settings.target} onChange={e=>patchSettings({target:e.target.value as Settings['target']})}><MenuItem value="main">YouTube Main</MenuItem><MenuItem value="backup">YouTube Backup</MenuItem><MenuItem value="both">Main + Backup</MenuItem></Select></FormControl><FormControl size="small"><Typography variant="caption" sx={{mb:.5}}>Default export quality</Typography><Select value={settings.quality} onChange={e=>patchSettings({quality:e.target.value as Settings['quality']})}><MenuItem value="4k">4K · 2160p</MenuItem><MenuItem value="1080p">1080p</MenuItem><MenuItem value="original">Original</MenuItem></Select></FormControl><FormControlLabel control={<Checkbox checked={settings.openAfter} onChange={e=>patchSettings({openAfter:e.target.checked})}/>} label="Open output folder after a run"/><Divider/><Typography variant="caption" color="text.secondary">Video encodes use H.264/AAC in MP4 with a 16:9 fit and black padding.</Typography><Button variant="outlined" onClick={()=>setSide(null)}>Done</Button></Stack>}</Drawer>
    <Snackbar open={!!toast} autoHideDuration={4500} onClose={()=>setToast('')} message={toast} anchorOrigin={{vertical:'bottom',horizontal:'center'}}/>
  </div>;
}

function ProgressRow({title,detail,percent,foot}:{title:string;detail:string;percent:number;foot?:string}){return <div><Stack direction="row" justifyContent="space-between" alignItems="baseline" gap={1}><Typography variant="body2" fontWeight={650}>{title}</Typography><Typography variant="caption" color="text.secondary">{detail}</Typography></Stack><LinearProgress variant="determinate" value={Math.min(100,Math.max(0,percent||0))} sx={{height:7,borderRadius:8,my:.65}}/><Stack direction="row" justifyContent="space-between"><Typography variant="caption" color="text.secondary">{foot||' '}</Typography><Typography variant="caption" fontWeight={700}>{pct(percent)}</Typography></Stack></div>}
function Info({icon,title,body}:{icon:ReactNode;title:string;body:string}){return <Stack direction="row" spacing={1.2}><div style={{color:'var(--accent)'}}>{icon}</div><div><Typography variant="caption" fontWeight={700}>{title}</Typography><Typography variant="caption" display="block" color="text.secondary">{body}</Typography></div></Stack>}
