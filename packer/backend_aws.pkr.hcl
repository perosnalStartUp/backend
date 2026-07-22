packer {
  required_plugins {
    amazon = {
      version = ">= 1.3.0"
      source  = "github.com/hashicorp/amazon"
    }
  }
}

locals {
  app_name = "personal-lora-backend"
}

source "amazon-ebs" "backend_ubuntu" {
  region        = var.aws_region
  instance_type = var.builder_instance_type
  ssh_username  = "ubuntu"

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  source_ami_filter {
    filters = {
      name                = "ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64*"
      root-device-type    = "ebs"
      virtualization-type = "hvm"
    }
    owners      = ["099720109477"]
    most_recent = true
  }

  ami_name        = "${local.app_name}-ubuntu2404-${formatdate("YYYYMMDD-hhmmss", timestamp())}"
  ami_description = "FastAPI backend AMI for ${local.app_name}"

  launch_block_device_mappings {
    device_name           = "/dev/sda1"
    volume_size           = var.root_volume_size
    volume_type           = "gp3"
    delete_on_termination = true
    encrypted             = true
  }

  tags = {
    App       = local.app_name
    GitCommit = var.git_commit_sha
    GitHubRun = var.github_run_id
    ManagedBy = "packer"
    Stage     = "dev"
  }
}

build {
  name    = "build-backend-ami"
  sources = ["source.amazon-ebs.backend_ubuntu"]

  provisioner "file" {
    source      = var.app_archive
    destination = "/tmp/personal-lora-backend.tar.gz"
  }

  provisioner "file" {
    source      = "${path.root}/packer_setup.sh"
    destination = "/tmp/packer_setup.sh"
  }

  provisioner "file" {
    source      = "${path.root}/personal-lora-backend.service"
    destination = "/tmp/personal-lora-backend.service"
  }

  provisioner "shell" {
    inline = [
      "chmod +x /tmp/packer_setup.sh",
      "sudo /tmp/packer_setup.sh",
    ]
  }

  provisioner "shell" {
    inline = [
      "sudo rm -f /tmp/personal-lora-backend.tar.gz /tmp/packer_setup.sh /tmp/personal-lora-backend.service",
    ]
  }

  post-processor "manifest" {
    output     = "manifest.json"
    strip_path = false
    custom_data = {
      app      = local.app_name
      stage    = "dev"
      built_by = "github-actions"
      git_sha  = var.git_commit_sha
      run_id   = var.github_run_id
    }
  }
}
