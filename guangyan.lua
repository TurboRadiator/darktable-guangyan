-- Guangyan. Load from the user's luarc. No external-editor or host privileges.
return function(root, python, worker_only)
  local dt = require "darktable"
  local name = "guangyan"
  local busy, installed = false, false
  local M = {}
  local windows = dt.configuration.running_os == "windows"
  local config = dt.configuration.config_dir
  local stage = "start"
  local run = worker_only or ""
  local function log(status, code)
    -- Only constant stage/status values and numbers. No file names or errors.
    pcall(function()
      local path = config.."/guangyan-launch.log"
      local f = io.open(path,"ab")
      if not f then return end
      if (f:seek("end") or 0) > 131072 then
        f:close()
        os.remove(path..".1")
        os.rename(path,path..".1")
        f = io.open(path,"ab")
        if not f then return end
      end
      local dt_ver = (tostring(dt.configuration.version):match("[%d.]+") or "unknown")
      f:write(string.format('{"time":"%s","run":"%s","stage":"%s","status":"%s","code":%d,"dt":"%s","os":"%s"}\n',
        os.date("!%Y-%m-%dT%H:%M:%SZ"),run,stage,status,tonumber(code) or 0,
        dt_ver,dt.configuration.running_os))
      f:close()
    end)
  end
  local function quote(s)
    if windows then
      if s:find('[%%!"\r\n]') then error("请使用不含百分号、感叹号或引号的安装目录和配置目录") end
      return '"' .. s .. '"'
    end
    return "'" .. tostring(s):gsub("'", "'\\''") .. "'"
  end
  local function execute(script,args)
    -- dt.control.execute uses system(). Never interpolate user photo paths.
    local cmd = quote(python or "python3").." -I -B -X utf8 "..quote(root.."/"..script)
    for _,v in ipairs(args) do cmd=cmd.." "..quote(tostring(v)) end
    if windows then
      cmd='"'..cmd..'"'
    else
      cmd="OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 "..cmd
    end
    return dt.control.execute(cmd)
  end
  local function write(path,content)
    local f=assert(io.open(path,"wb"))
    local ok,err=f:write(content)
    local closed=f:close()
    assert(ok and closed,err)
  end
  local function read(path)
    local f = io.open(path, 'rb')
    if not f then return nil end
    local s = f:read('*a')
    f:close()
    return s
  end
  local function cleanup(dir)
    for _, file in ipairs({'input.png','source','config','result','params.json','error','skip','catalog','notice','chosen','active'}) do
      os.remove(dir..'/'..file)
    end
    if windows then
      execute("gy_job.py",{"close",dir})
    else
      os.remove(dir)
    end
  end
  local function original_path(image)
    return image.path..(windows and "\\" or "/")..image.filename
  end
  local function readable(path)
    local f=io.open(path,"rb")
    if not f then return false end
    f:close()
    return true
  end
  local function unavailable(image)
    if readable(original_path(image)) then return false end
    -- Let darktable try its own full-resolution local copy. On Windows,
    -- Lua's io.open may also reject Unicode paths that darktable can read.
    local ok,cached=pcall(function() return image.local_copy end)
    return not windows and not (ok and cached)
  end
  local function recover(image,dir)
    stage="source_recovery"
    log("begin")
    local source=original_path(image)
    write(dir.."/source",source)
    write(dir.."/config",config)
    local code=execute("main.py",{dir,"@source","locate",1})
    if code~=0 then error("无法打开照片选择窗口，请接回存储卡或在光台重新选择原片") end
    local chosen=read(dir.."/chosen")
    if not chosen then log("cancel"); return nil end
    if chosen==source then log("retry"); return image end
    -- Import only the file explicitly confirmed in the chooser. Do not
    -- relocate the original film roll or transfer settings to another photo.
    local selected=dt.database.import(chosen)
    if not selected then error("darktable 无法导入所选照片") end
    log("selected")
    return selected
  end
  local function run_one(image,dir,mode,count)
    for _, file in ipairs({'input.png','result','error','skip','catalog','notice'}) do
      os.remove(dir..'/'..file)
    end
    stage="darktable_png"
    log("begin")
    local fmt = dt.new_format("png")
    fmt.bpp = 16
    fmt.max_width, fmt.max_height = 0, 0
    local path = dir..'/input.png'
    local ok,err=pcall(fmt.write_image,fmt,image,path,false)
    local f = io.open(path,'rb')
    local header = f and f:read(26)
    local len = f and f:seek('end')
    if f then f:close() end
    if not ok or not len or len < 30 then
      if not readable(original_path(image)) then return "offline" end
      if not ok then error(err) end
      error("darktable 显影失败，请检查原片是否损坏及临时目录空间")
    end
    if not header or header:byte(25) ~= 16 then
      error("darktable 未生成 16 位 PNG，请检查导出格式")
    end
    write(dir.."/source",original_path(image))
    write(dir.."/config",config)
    -- If the original has no GPS fix, pass any location assigned in darktable.
    -- Do not interpolate private coordinates into command-line arguments.
    local catalog = assert(io.open(dir..'/catalog', 'wb'))
    local function coordinate(value, limit)
      return type(value) == 'number' and math.abs(value) <= limit
    end
    local function write_coord(value)
      catalog:write((string.format('%.10f',value):gsub(',', '.')), '\n')
    end
    if coordinate(image.latitude,90) and coordinate(image.longitude,180) then
      write_coord(image.latitude)
      write_coord(image.longitude)
      if coordinate(image.elevation,100000) then write_coord(image.elevation) end
    end
    catalog:close()
    stage="worker_launch"
    log("begin")
    local code=execute("main.py",{dir,"@source",mode,count})
    log(code==0 and "exit" or "failed",code)
    local result = read(dir..'/result')
    local err = read(dir..'/error')
    if err then error(err) end
    if read(dir..'/skip') then return 'skip' end
    if not result then
      if code ~= 0 then error("运行失败，请运行 install.py --offline 检查依赖") end
      return 'cancel'
    end
    stage="import"
    local copy = dt.database.import(result)
    if not copy then error("副本已保存，自动导入失败") end
    copy:group_with(image)
    copy.rating = image.rating
    log('ok')
    return 'done',copy
  end
  local offline_hint="原片不可读，请接回存储卡或在光台更新文件夹位置"
  local function process(image,dir,mode,count,single)
    local status,copy
    if unavailable(image) then status="offline"
    else status,copy=run_one(image,dir,mode,count) end
    if status~="offline" then return status,copy end
    stage="source"
    log("unavailable")
    if mode~="edit" or not single then return "offline" end
    local selected=recover(image,dir)
    if not selected then return "cancel" end
    return run_one(selected,dir,mode,1)
  end
  -- The installed panel owns the job. A versioned worker supplies the
  -- processing functions without installing duplicate buttons or shortcuts.
  if worker_only then return process end
  local function select_worker(dir)
    stage="update"
    local code=execute("gy_update.py",{dir,config})
    if code~=0 then error("update unavailable") end
    local key=read(dir.."/active")
    if not key then return process end
    assert(#key==64 and key:match("^[0-9a-f]+$"))
    local folder=root.."/.guangyan-updates/"..key
    local worker=dofile(folder.."/guangyan.lua")(folder,python,run)
    assert(type(worker)=="function")
    return worker
  end
  function M.run(mode, inputs)
    if busy then dt.print("光颜正在处理，请稍候"); return end
    local images = inputs or dt.gui.action_images
    if #images==0 then dt.print("请先选择照片"); return end
    busy=true
    stage="job"
    run=string.format("%x-%08x",os.time(),math.random(0,0x7fffffff))
    local dir=dt.configuration.tmp_dir.."/guangyan-"..run
    -- Atomic private mkdir. A collision fails closed and never reuses a job.
    local created,code=pcall(execute,"gy_job.py",{"create",dir})
    if not created or code~=0 then
      busy=false
      log("failed",code)
      dt.print("光颜无法启动 Python 或创建临时目录，请查看 guangyan-launch.log")
      return
    end
    log("ok")
    local selected,worker=pcall(select_worker,dir)
    if not selected then log("fallback");worker=process end
    local stop = false
    local job = dt.gui.create_job("光颜 · AI 人像精修",true,function() stop=true end)
    local done,skipped,failed,last,why,notice = 0,0,0,nil,nil,nil
    local first=true
    local ok,err = pcall(function()
      for i,img in ipairs(images) do
        if stop then break end
        dt.print("光颜 · 正在处理 "..i.." / "..#images)
        -- Offline entries cannot produce a recipe. Start with the first
        -- available image, even when it isn't the first selected item.
        local count=first and (#images-skipped) or #images
        local success,status,copy=pcall(worker,img,dir,first and mode or "reuse",count,#images==1)
        if not success then
          failed=failed+1
          log('failed')
          why=tostring(status):match("([^:]+)$") or tostring(status)
          dt.print_error("Guangyan: "..tostring(status))
          if first and not read(dir..'/params.json') then break end
        elseif status=='offline' then skipped=skipped+1; notice=offline_hint
        elseif status=='cancel' then stop=true; break
        elseif status=='skip' then skipped=skipped+1
        else done=done+1; last=copy; notice=read(dir..'/notice') or notice end
        if status~="offline" then first=false end
        job.percent=i/#images
      end
    end)
    busy=false
    stage="cleanup"
    local cleared=pcall(cleanup,dir)
    if not cleared then log("failed") end
    stage="batch"
    log((ok and failed==0) and "ok" or "failed",failed)
    job.valid=false
    if not ok then dt.print_error(tostring(err));dt.print("光颜 · 出错 "..tostring(err));return end
    local msg=string.format("光颜 · 导入 %d 张，跳过 %d 张，失败 %d 张",done,skipped,failed)
    if stop then msg="已取消 · "..msg end
    if why or notice then msg=msg.." · "..(why or notice) end
    dt.print(msg)
    if last and #images==1 and dt.gui.current_view().id=="darkroom" then
      dt.gui.views.darkroom.display_image(last)
    end
    return done,skipped,failed,last
  end
  function M.install()
    if installed then return end
    local box=dt.new_widget("box"){orientation="vertical",
      dt.new_widget("button"){label="打开光颜工作台",tooltip="预览、调节和保存副本。多选时在第一张上调节，同步应用到其余照片。",
        clicked_callback=function() M.run("edit") end},
      dt.new_widget("button"){label="一键自然精修",tooltip="直接应用自然精修，再导入 16 位 PNG 副本。没有检测到人脸则跳过。",
        clicked_callback=function() M.run("quick") end},
      dt.new_widget("label"){label="工作台  ·  16 位 TIFF / PNG  ·  JPG"},
      dt.new_widget("label"){label="默认保留原片元数据及位置"}
    }
    dt.register_lib(name,"光颜 · AI 人像精修",true,false,{
      [dt.gui.views.lighttable]={"DT_UI_CONTAINER_PANEL_RIGHT_CENTER",91},
      [dt.gui.views.darkroom]={"DT_UI_CONTAINER_PANEL_LEFT_CENTER",99}
    },box,nil,nil)
    dt.register_event(name,"shortcut",function() M.run("edit") end,"光颜 · 打开工作台")
    installed=true
    dt.print_log("Guangyan panel registered")
  end
  -- The script manager may run this file while GTK is still building the
  -- main window. Wait for darktable's view-changed notification in that case.
  if darktable_gui_safe or (darktable_gui_safe==nil and dt.gui.current_view().id=='lighttable') then
    M.install()
  else
    dt.register_event(name.."_init","view-changed",function(_,_,view)
      if view.id=="lighttable" or view.id=="darkroom" then M.install() end
    end)
  end
  return M
end
