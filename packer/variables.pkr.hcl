variable "aws_region" {
  type        = string
  description = "AWS region used to build the AMI."
  default     = "us-east-1"
}

variable "builder_instance_type" {
  type        = string
  description = "Temporary EC2 instance type used by Packer."
  default     = "t2.micro"
}

variable "root_volume_size" {
  type        = number
  description = "Root EBS volume size in GB for the AMI."
  default     = 25
}

variable "app_archive" {
  type        = string
  description = "Path to the backend source archive uploaded into the AMI."
}

variable "git_commit_sha" {
  type        = string
  description = "Git commit packaged into the AMI."
  default     = "local"
}

variable "github_run_id" {
  type        = string
  description = "GitHub Actions run that produced the AMI."
  default     = "local"
}
