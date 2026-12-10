on run
	try
		display dialog "自動安裝或修復 Review Studio。請先儲存 IINA 的工作。" buttons {"取消", "一鍵安裝／修復"} default button 2 cancel button 1
		set resourcesPath to POSIX path of (path to resource "repair.sh")
		set resultText to do shell script "/bin/bash " & quoted form of resourcesPath
		display dialog resultText buttons {"完成"} default button 1 with icon note
	on error errMsg number errNum
		if errNum is not -128 then display alert "修復未完成" message errMsg as critical
	end try
end run
