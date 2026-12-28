# To source. Runs an app with the restrictions the Supervisor gives it, and tells what its security profile refused.
# Without AppArmor on the machine, the profile is not tried, and that is said.

# confine <app folder>: sets `options`, those of `docker run`.
confine() {
    options=(--security-opt seccomp=unconfined --tmpfs /tmp --tmpfs /dev/shm)
    if [ "$(cat /sys/module/apparmor/parameters/enabled 2> /dev/null)" = Y ]; then
        sudo sysctl --quiet kernel.printk_ratelimit=0  # or some refusals would not be told
        sudo apparmor_parser --replace "$1/apparmor.txt"
        options+=(--security-opt "apparmor=$1")
    elif [ -n "${CI:-}" ]; then
        echo "AppArmor is missing: the security profile cannot be tried"
        return 1
    else
        echo "No AppArmor here: $1 runs without its security profile"
    fi
}

# refused <app folder>: what its profile refused since the machine started.
refused() {
    if [ "$(cat /sys/module/apparmor/parameters/enabled 2> /dev/null)" = Y ]; then
        sudo dmesg | grep 'apparmor="DENIED"' | grep "profile=\"$1\"" || true
    fi
}
