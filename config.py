"""
Configuration management for AWS Resource Usage Tracker.
"""

import os
from typing import List, Dict, Any
from dataclasses import dataclass


@dataclass
class AWSConfig:
    """AWS configuration settings."""
    default_region: str = 'us-east-1'
    profile: str = 'default'
    regions: List[str] = None
    
    def __post_init__(self):
        if self.regions is None:
            self.regions = [os.getenv('AWS_DEFAULT_REGION', self.default_region)]


@dataclass
class ThresholdConfig:
    """Threshold configuration for resource analysis."""
    cpu_threshold: float = 5.0  # CPU utilization percentage
    idle_days: int = 7  # Number of days to consider for idle check
    network_threshold_mb: float = 10.0  # Network activity in MB
    
    def __post_init__(self):
        self.cpu_threshold = float(os.getenv('CPU_THRESHOLD', self.cpu_threshold))
        self.idle_days = int(os.getenv('IDLE_DAYS', self.idle_days))
        self.network_threshold_mb = float(os.getenv('NETWORK_THRESHOLD_MB', self.network_threshold_mb))


@dataclass
class FilterConfig:
    """Resource filtering configuration."""
    ignore_tags: List[str] = None
    
    def __post_init__(self):
        if self.ignore_tags is None:
            ignore_tags_env = os.getenv('IGNORE_TAGS', 'production,critical,do-not-stop,do-not-delete,do-not-release')
            self.ignore_tags = [tag.strip() for tag in ignore_tags_env.split(',')]


@dataclass
class SlackConfig:
    """Slack notification configuration."""
    webhook_url: str = None
    channel: str = '#aws-alerts'
    username: str = 'AWS Resource Tracker'
    icon_emoji: str = ':aws:'
    max_alerts_per_message: int = 50
    send_summary_only: bool = False
    
    def __post_init__(self):
        self.webhook_url = os.getenv('SLACK_WEBHOOK_URL')
        self.channel = os.getenv('SLACK_CHANNEL', self.channel)
        self.username = os.getenv('SLACK_USERNAME', self.username)
        self.icon_emoji = os.getenv('SLACK_ICON_EMOJI', self.icon_emoji)
        self.max_alerts_per_message = int(os.getenv('MAX_ALERTS_PER_MESSAGE', self.max_alerts_per_message))
        self.send_summary_only = os.getenv('SEND_SUMMARY_ONLY', 'false').lower() == 'true'
    
    def is_configured(self) -> bool:
        """Check if Slack is properly configured."""
        return bool(self.webhook_url)


@dataclass
class LoggingConfig:
    """Logging configuration."""
    level: str = 'INFO'
    log_file: str = 'aws_resource_tracker.log'
    
    def __post_init__(self):
        self.level = os.getenv('LOG_LEVEL', self.level)
        self.log_file = os.getenv('LOG_FILE', self.log_file)


@dataclass
class ReportConfig:
    """Report generation configuration."""
    output_directory: str = '.'
    include_tags: bool = True
    include_metrics: bool = True
    max_resources_per_report: int = 1000
    
    def __post_init__(self):
        self.output_directory = os.getenv('OUTPUT_DIRECTORY', self.output_directory)
        self.include_tags = os.getenv('INCLUDE_TAGS', 'true').lower() == 'true'
        self.include_metrics = os.getenv('INCLUDE_METRICS', 'true').lower() == 'true'
        self.max_resources_per_report = int(os.getenv('MAX_RESOURCES_PER_REPORT', self.max_resources_per_report))


class Config:
    """Main configuration class."""
    
    def __init__(self):
        self.aws = AWSConfig()
        self.thresholds = ThresholdConfig()
        self.filters = FilterConfig()
        self.slack = SlackConfig()
        self.logging = LoggingConfig()
        self.reports = ReportConfig()
    
    @classmethod
    def from_env(cls) -> 'Config':
        """Create configuration from environment variables."""
        return cls()
    
    def validate(self) -> Dict[str, Any]:
        """Validate configuration and return any issues."""
        issues = []
        
        # Validate AWS configuration
        if not self.aws.regions:
            issues.append("No AWS regions specified")
        
        # Validate thresholds
        if self.thresholds.cpu_threshold < 0 or self.thresholds.cpu_threshold > 100:
            issues.append("CPU threshold must be between 0 and 100")
        
        if self.thresholds.idle_days < 1:
            issues.append("Idle days must be at least 1")
        
        # Validate Slack configuration
        if self.slack.is_configured():
            if not self.slack.webhook_url.startswith('https://hooks.slack.com/'):
                issues.append("Invalid Slack webhook URL format")
        
        # Validate logging
        valid_log_levels = ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
        if self.logging.level not in valid_log_levels:
            issues.append(f"Invalid log level. Must be one of: {', '.join(valid_log_levels)}")
        
        return {
            'valid': len(issues) == 0,
            'issues': issues
        }
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary."""
        return {
            'aws': {
                'default_region': self.aws.default_region,
                'profile': self.aws.profile,
                'regions': self.aws.regions
            },
            'thresholds': {
                'cpu_threshold': self.thresholds.cpu_threshold,
                'idle_days': self.thresholds.idle_days,
                'network_threshold_mb': self.thresholds.network_threshold_mb
            },
            'filters': {
                'ignore_tags': self.filters.ignore_tags
            },
            'slack': {
                'webhook_url': '***' if self.slack.webhook_url else None,
                'channel': self.slack.channel,
                'username': self.slack.username,
                'icon_emoji': self.slack.icon_emoji,
                'max_alerts_per_message': self.slack.max_alerts_per_message,
                'send_summary_only': self.slack.send_summary_only,
                'configured': self.slack.is_configured()
            },
            'logging': {
                'level': self.logging.level,
                'log_file': self.logging.log_file
            },
            'reports': {
                'output_directory': self.reports.output_directory,
                'include_tags': self.reports.include_tags,
                'include_metrics': self.reports.include_metrics,
                'max_resources_per_report': self.reports.max_resources_per_report
            }
        }
    
    def print_config(self):
        """Print current configuration (with sensitive data masked)."""
        import json
        config_dict = self.to_dict()
        print("Current Configuration:")
        print(json.dumps(config_dict, indent=2))


# Global configuration instance
config = Config.from_env()
