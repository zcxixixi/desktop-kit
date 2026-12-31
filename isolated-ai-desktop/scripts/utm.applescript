-- Use UTM's own scripting bridge. Every mutating action has a scoped target.
on run argv
    set op to item 1 of argv
    set labelText to item 2 of argv
    if op is "desktop" or op is "gateway" then set img to POSIX file (item 3 of argv)
    if op is "seed" then set seedFile to POSIX file (item 5 of argv)
    tell application "UTM"
        with timeout of 1800 seconds
            if op is "desktop" or op is "gateway" then
                if exists virtual machine named labelText then error "Name already exists. Inspect instead of creating another machine."
                if op is "desktop" then
                    set guest to make new virtual machine with properties {backend:qemu, configuration:{name:labelText, icon:"debian", architecture:"aarch64", machine:"virt", memory:4096, cpu cores:2, hypervisor:true, uefi:true, rng device:true, directory share mode:none, drives:{{interface:VirtIO, source:img}}, network interfaces:{{mode:host, hardware:"virtio-net-pci"}}, displays:{{hardware:"virtio-gpu-pci", dynamic resolution:true, native resolution:false}}}}
                else
                    set guest to make new virtual machine with properties {backend:qemu, configuration:{name:labelText, icon:"openwrt", architecture:"aarch64", machine:"virt", memory:1024, cpu cores:1, hypervisor:true, uefi:true, rng device:true, directory share mode:none, drives:{{interface:VirtIO, source:img}}, network interfaces:{{mode:host, hardware:"virtio-net-pci"},{mode:host, hardware:"virtio-net-pci"}}, displays:{{hardware:"virtio-gpu-pci", dynamic resolution:false, native resolution:false}}}}
                end if
                return id of guest
            end if
            set expectedID to item 3 of argv
            set guest to virtual machine id expectedID
            if (name of guest as text) is not labelText then error "Name mismatch"
            if op is "serial" then
                if status of guest is not started then error "Not running"
                return address of serial port 1 of guest
            end if
            if status of guest is not stopped then error "Must be stopped"
            if op is "reload" then
                reload configuration guest
            else if op is "seed" then
                set diskID to item 4 of argv
                set oldConfig to get configuration of guest
                set diskItem to first item of (drives of oldConfig)
                if id of diskItem is not diskID then error "Primary disk mismatch"
                update configuration guest with {drives:{{id:diskID, guest size:20480}, {interface:VirtIO, raw:true, source:seedFile}}}
            else
                error "Unknown operation"
            end if
            return id of guest
        end timeout
    end tell
end run
