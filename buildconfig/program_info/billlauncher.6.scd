billlauncher(6)


# NAME

billlauncher - a launcher and instance manager for Minecraft.


# SYNOPSIS

*billlauncher* [OPTIONS...]


# DESCRIPTION

Bill Launcher is a custom launcher for Minecraft that allows you to easily manage
multiple installations of Minecraft at once. It also allows you to easily
install and remove mods by simply dragging and dropping.
Here are the current features of Bill Launcher.

# OPTIONS

*-d, --dir*=DIRECTORY
	Use DIRECTORY as the Bill Launcher root.

*-l, --launch*=INSTANCE_ID
	Launch the instance specified by INSTANCE_ID.

*--show*=INSTANCE_ID
	Show the configuration window of the instance specified by INSTANCE_ID.

*--alive*
	Write a small 'live.check' file after Bill Launcher starts.

*-h, --help*
	Display help text and exit.

*-v, --version*
	Display program version and exit.

*-a, --profile*=PROFILE
	Use the account specified by PROFILE (only valid in combination with --launch).

# EXIT STATUS

*0*
	Success

*1*
	Failure (syntax or usage error; configuration error; unexpected error).

# BUGS

https://github.com/evanthiageorgiou-bot/bill-launcher/issues

# RESOURCES

GitHub: https://github.com/evanthiageorgiou-bot/bill-launcher

Main website: https://prismlauncher.org

# AUTHORS

Bill Launcher Contributors
