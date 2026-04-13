"""
EC2 instance checker for identifying unused and underutilized instances.
"""

import os
import logging
from typing import Dict, List, Any, Optional
import boto3
from botocore.exceptions import ClientError, BotoCoreError
from cloudwatch_utils import CloudWatchUtils


class EC2Checker:
    """Checker for EC2 instances."""
    
    def __init__(self, cloudwatch_utils: CloudWatchUtils):
        self.logger = logging.getLogger(__name__)
        self.cloudwatch_utils = cloudwatch_utils
        self.ec2_clients = {}
        
        # Configuration thresholds
        self.cpu_threshold = float(os.getenv('CPU_THRESHOLD', '5.0'))  # 5% CPU threshold
        self.idle_days = int(os.getenv('IDLE_DAYS', '7'))  # 7 days for idle check
        
        # Cost estimates (per hour, USD)
        self.instance_costs = {
            't2.nano': 0.0058,
            't2.micro': 0.0116,
            't2.small': 0.023,
            't2.medium': 0.046,
            't2.large': 0.093,
            't2.xlarge': 0.186,
            't2.2xlarge': 0.371,
            't3.nano': 0.0052,
            't3.micro': 0.0104,
            't3.small': 0.021,
            't3.medium': 0.042,
            't3.large': 0.083,
            't3.xlarge': 0.166,
            't3.2xlarge': 0.333,
            'm5.large': 0.096,
            'm5.xlarge': 0.192,
            'm5.2xlarge': 0.384,
            'm5.4xlarge': 0.768,
            'c5.large': 0.085,
            'c5.xlarge': 0.17,
            'c5.2xlarge': 0.34,
            'c5.4xlarge': 0.68,
        }
    
    def _get_ec2_client(self, region: str):
        """Get or create EC2 client for specified region."""
        if region not in self.ec2_clients:
            self.ec2_clients[region] = boto3.client('ec2', region_name=region)
        return self.ec2_clients[region]
    
    def _get_instance_cost(self, instance_type: str) -> float:
        """Get estimated hourly cost for instance type."""
        return self.instance_costs.get(instance_type, 0.1)  # Default $0.1/hour if unknown
    
    def _should_ignore_instance(self, tags: List[Dict[str, str]]) -> bool:
        """Check if instance should be ignored based on tags."""
        if not tags:
            return False
            
        tag_dict = {tag['Key'].lower(): tag['Value'].lower() for tag in tags}
        
        # Ignore instances with specific tags
        ignore_tags = os.getenv('IGNORE_TAGS', 'production,critical,do-not-stop').split(',')
        
        for ignore_tag in ignore_tags:
            ignore_tag = ignore_tag.strip().lower()
            for key, value in tag_dict.items():
                if ignore_tag in key or ignore_tag in value:
                    return True
        
        return False
    
    def check_instances(self, region: str) -> List[Dict[str, Any]]:
        """
        Check all EC2 instances in the specified region.
        
        Args:
            region: AWS region to check
            
        Returns:
            List of dictionaries containing instance analysis results
        """
        try:
            client = self._get_ec2_client(region)
            
            # Get all instances
            response = client.describe_instances()
            
            results = []
            
            for reservation in response['Reservations']:
                for instance in reservation['Instances']:
                    result = self._analyze_instance(instance, region)
                    if result:
                        results.append(result)
            
            self.logger.info(f"Analyzed {len(results)} EC2 instances in {region}")
            return results
            
        except (ClientError, BotoCoreError) as e:
            self.logger.error(f"Error checking EC2 instances in {region}: {str(e)}")
            return []
    
    def _analyze_instance(self, instance: Dict[str, Any], region: str) -> Optional[Dict[str, Any]]:
        """Analyze a single EC2 instance."""
        instance_id = instance['InstanceId']
        instance_type = instance['InstanceType']
        state = instance['State']['Name']
        tags = instance.get('Tags', [])
        
        # Check if instance should be ignored
        if self._should_ignore_instance(tags):
            self.logger.debug(f"Ignoring instance {instance_id} due to tags")
            return None
        
        result = {
            'resource_id': instance_id,
            'resource_type': 'ec2_instance',
            'region': region,
            'instance_type': instance_type,
            'state': state,
            'tags': {tag['Key']: tag['Value'] for tag in tags},
            'launch_time': instance['LaunchTime'].isoformat(),
            'status': 'active',
            'reason': '',
            'estimated_monthly_cost': 0.0,
            'metrics': {}
        }
        
        # Calculate estimated monthly cost
        hourly_cost = self._get_instance_cost(instance_type)
        result['estimated_monthly_cost'] = hourly_cost * 24 * 30  # 30 days
        
        if state == 'stopped':
            result['status'] = 'unused'
            result['reason'] = 'Instance is stopped'
            return result
        
        if state == 'terminated':
            return None  # Skip terminated instances
        
        if state == 'running':
            # Get CloudWatch metrics
            cpu_metrics = self.cloudwatch_utils.get_cpu_utilization(instance_id, region, self.idle_days)
            network_metrics = self.cloudwatch_utils.get_network_utilization(instance_id, region, self.idle_days)
            
            result['metrics'] = {
                'cpu_utilization': cpu_metrics,
                'network_utilization': network_metrics
            }
            
            # Determine if underutilized
            if cpu_metrics['error']:
                result['status'] = 'underutilized'
                result['reason'] = f'Unable to get CPU metrics: {cpu_metrics["error"]}'
            elif cpu_metrics['average_cpu'] < self.cpu_threshold:
                result['status'] = 'underutilized'
                result['reason'] = f'Low CPU utilization: {cpu_metrics["average_cpu"]}% (threshold: {self.cpu_threshold}%)'
            elif network_metrics.get('networkin', 0) == 0 and network_metrics.get('networkout', 0) == 0:
                result['status'] = 'underutilized'
                result['reason'] = 'No network activity detected'
            else:
                result['status'] = 'active'
                result['reason'] = f'CPU utilization: {cpu_metrics["average_cpu"]}%'
        
        return result
    
    def get_instance_details(self, instance_id: str, region: str) -> Optional[Dict[str, Any]]:
        """Get detailed information about a specific instance."""
        try:
            client = self._get_ec2_client(region)
            
            response = client.describe_instances(InstanceIds=[instance_id])
            
            if not response['Reservations']:
                return None
            
            instance = response['Reservations'][0]['Instances'][0]
            return self._analyze_instance(instance, region)
            
        except (ClientError, BotoCoreError) as e:
            self.logger.error(f"Error getting details for instance {instance_id}: {str(e)}")
            return None
    
    def stop_unused_instances(self, region: str, dry_run: bool = True) -> List[str]:
        """
        Stop unused instances (for automated cleanup).
        
        Args:
            region: AWS region
            dry_run: If True, only report what would be stopped
            
        Returns:
            List of instance IDs that would be/were stopped
        """
        instances = self.check_instances(region)
        stopped_instances = []
        
        for instance in instances:
            if instance['status'] in ['unused', 'underutilized']:
                instance_id = instance['resource_id']
                
                if dry_run:
                    self.logger.info(f"DRY RUN: Would stop instance {instance_id}")
                    stopped_instances.append(instance_id)
                else:
                    try:
                        client = self._get_ec2_client(region)
                        client.stop_instances(InstanceIds=[instance_id])
                        self.logger.info(f"Stopped instance {instance_id}")
                        stopped_instances.append(instance_id)
                    except (ClientError, BotoCoreError) as e:
                        self.logger.error(f"Failed to stop instance {instance_id}: {str(e)}")
        
        return stopped_instances
