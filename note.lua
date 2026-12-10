local mp=require 'mp'
local u=require 'mp.utils'
local root=os.getenv('HOME')..'/Library/Application Support/IINA Review Studio'
local overlay=mp.create_osd_overlay('ass-events')
local visible=true
local busy=false
local function tc(t)
 local n=math.floor(math.max(0,t)*1000+0.5)
 return string.format('%02d:%02d:%02d.%03d',math.floor(n/3600000),math.floor(n/60000)%60,math.floor(n/1000)%60,n%1000)
end
mp.add_periodic_timer(0.03,function()
 local t=mp.get_property_number('time-pos')
 if not t or not visible then overlay:remove();return end
 overlay.res_x=1280;overlay.res_y=720;overlay.data='{\\an7\\pos(24,24)\\fs28\\bord3}'..tc(t);overlay:update()
end)
mp.add_forced_key_binding('T','review-clock',function() visible=not visible end)
local function review()
 if busy then return end
 local p=mp.get_property('path');local t=mp.get_property_number('time-pos')
 if not p or not t or p:match('^%a[%w+.-]*://') then return end
 if p:sub(1,1)~='/' then p=u.join_path(mp.get_property('working-directory'),p) end
 mp.set_property_bool('pause',true);t=mp.get_property_number('time-pos',t)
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
