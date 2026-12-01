# Running on Nix

## Putting it in your system configuration

### On flakes-enabled nix

#### Directly installing

The `billlauncher` flake provides a package which you can install along with
the rest of your packages

```nix
# In your flake.nix:
{
  inputs = {
    billlauncher.url = "github:BillLauncher/BillLauncher";
  };
}
```

```nix
# And in your system configuration:
environment.systemPackages = [ billlauncher.packages.${pkgs.system}.billlauncher ];

# Or in your home-manager configuration:
home.packages = [ billlauncher.packages.${pkgs.system}.billlauncher ];
```

#### Using the overlay

Alternatively, you can overlay the billlauncher version in nixpkgs which will
allow you to install using `pkgs` as you normally would while also using the
latest version

```nix
# In your flake.nix:
{
  inputs = {
    billlauncher.url = "github:BillLauncher/BillLauncher";
  };
}
```

```nix
# And in your system configuration:
nixpkgs.overlays = [ inputs.billlauncher.overlay ];
environment.systemPackages = [ pkgs.billlauncher ];

# Or in your home-manager configuration:
config.nixpkgs.overlays = [ inputs.billlauncher.overlay ];
home.packages = [ pkgs.billlauncher ];
```

### Without flakes-enabled nix

#### Using channels

```sh
nix-channel --add https://github.com/evanthiageorgiou-bot/bill-launcher/archive/master.tar.gz billlauncher
nix-channel --update billlauncher
nix-env -iA billlauncher
```

#### Using the overlay

```nix
# In your configuration.nix:
{
  nixpkgs.overlays = [
    (import (builtins.fetchTarball "https://github.com/evanthiageorgiou-bot/bill-launcher/archive/develop.tar.gz")).overlay
  ];

  environment.systemPackages = with pkgs; [ billlauncher ];
}
```

## Running ad-hoc

If you're on a flakes-enabled nix you can run the launcher in one-line

```sh
nix run github:BillLauncher/BillLauncher
```
