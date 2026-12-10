local mp=require 'mp'
local u=require 'mp.utils'
local root=os.getenv('HOME')..'/Library/Application Support/IINA Review Studio'
local overlay=mp.create_osd_overlay('ass-events')
local visible=true
mp.set_property_number('osd-level',1)
local busy=false
local function tc(t)
 local n=math.floor(math.max(0,t)*1000+0.5)
 return string.format('%02d:%02d:%02d.%03d',math.floor(n/3600000),math.floor(n/60000)%60,math.floor(n/1000)%60,n%1000)
end
local filename_visible=true
local loaded=false
local last_data=nil
local function clear()
 overlay:remove()
 last_data=nil
end
local function refresh()
 if not loaded then return end
 local t=mp.get_property_number('time-pos')
 local name=mp.get_property('filename')
 if not t or not name or (not visible and not filename_visible) then
  if last_data then clear() end
  return
 end
 local lines={}
 if filename_visible then
  -- Escape untrusted filename for ASS rendering.
  name=name:gsub('[\r\n]',' '):gsub('\\','\\'..'\239\187\191'):gsub('{','\\{'):gsub('}','\\}')
  lines[#lines+1]=name
 end
 if visible then lines[#lines+1]=tc(t) end
 local data='{\\an7\\pos(24,24)\\fs28\\bord3}'..table.concat(lines,'\\N')
 if data==last_data then return end
 overlay.res_x=1280;overlay.res_y=720;overlay.data=data;overlay:update()
 last_data=data
end
mp.register_event('start-file',function() loaded=false;clear() end)
mp.register_event('end-file',function() loaded=false;clear() end)
mp.register_event('file-loaded',function() loaded=true;clear();refresh() end)
mp.observe_property('filename','string',function() refresh() end)
mp.add_periodic_timer(0.03,refresh)
mp.add_forced_key_binding('T','review-clock',function() visible=not visible;refresh() end)
mp.add_forced_key_binding('F','review-filename',function() filename_visible=not filename_visible;refresh() end)
local function review()
 mp.osd_message('Review Studio: N received',2)
 if busy then mp.osd_message('Review Studio is busy',3);return end
 local p=mp.get_property('path');local t=mp.get_property_number('time-pos')
 if not p or not t or p:match('^%a[%w+.-]*://') then mp.osd_message('Review Studio: local video required',3);return end
 if p:sub(1,1)~='/' then p=u.join_path(mp.get_property('working-directory'),p) end
 mp.set_property_bool('pause',true);t=mp.get_property_number('time-pos',t)
 if not u.file_info(root..'/Studio') then mp.osd_message('Review Studio executable missing',4);return end
 local id=tostring(os.time())..'-'..tostring(math.random(100000,999999));local shot=root..'/'..id..'.png';local jump=root..'/'..id..'.seek'
 local ok=pcall(mp.commandv,'screenshot-to-file',shot,'video')
 if not ok or not u.file_info(shot) then mp.osd_message('Screenshot failed');return end
 busy=true
 mp.command_native_async({name='subprocess',playback_only=false,args={root..'/Studio',shot,p,tc(t),tostring(t),jump}},function(success,result)
  busy=false;os.remove(shot)
  local f=io.open(jump,'r');if f then local n=tonumber(f:read('*a'));f:close();os.remove(jump);if n and mp.get_property('path') then local current=mp.get_property('path');if current:sub(1,1)~='/' then current=u.join_path(mp.get_property('working-directory'),current) end;if current==p then mp.commandv('seek',n,'absolute+exact') end end end
  if not success or (result and result.status~=0) then mp.osd_message('Review Studio failed',4) end
 end)
end
mp.add_forced_key_binding('n','review-note',review)
mp.add_forced_key_binding('N','review-note-upper',review)

mp.register_script_message('review-note',review)
mp.osd_message('Review Studio loaded',3)
mp.msg.info('Review Studio loaded; N binding registered')
